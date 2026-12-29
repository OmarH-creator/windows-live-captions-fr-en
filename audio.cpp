#define NOMINMAX
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <cstdio>
#include <mmdeviceapi.h>
#include <vector>
#include <windows.h>
#include <wrl.h>
using namespace Microsoft::WRL;
struct CaptureHandler final
    : RuntimeClass<RuntimeClassFlags<ClassicCom>,
                   IActivateAudioInterfaceCompletionHandler, FtmBase> {
  HANDLE done = CreateEvent(nullptr, FALSE, FALSE, nullptr);
  HRESULT result = E_PENDING;
  ComPtr<IAudioClient> client;
  ~CaptureHandler() { CloseHandle(done); }
  STDMETHODIMP
  ActivateCompleted(IActivateAudioInterfaceAsyncOperation *op) override {
    ComPtr<IUnknown> u;
    HRESULT status;
    result = op->GetActivateResult(&status, &u);
    if (SUCCEEDED(result))
      result = status;
    if (SUCCEEDED(result))
      result = u.As(&client);
    SetEvent(done);
    return S_OK;
  }
};
#define CHECK(x)                                                               \
  do {                                                                         \
    HRESULT hr = (x);                                                          \
    if (FAILED(hr)) {                                                          \
      fprintf(stderr, "Audio error %08lx at line %d", hr, __LINE__);           \
      return 2;                                                                \
    }                                                                          \
  } while (0)
int main(int argc, char **argv) {
  if (argc != 3)
    return 1;
  DWORD target = strtoul(argv[1], nullptr, 10),
        parent = strtoul(argv[2], nullptr, 10);
  HANDLE watchers[] = {CreateEvent(nullptr, FALSE, FALSE, nullptr),
                       OpenProcess(SYNCHRONIZE, FALSE, parent),
                       target ? OpenProcess(SYNCHRONIZE, FALSE, target)
                              : nullptr};
  if (!watchers[1] || (target && !watchers[2])) {
    fprintf(stderr, "App closed or unavailable. Refresh the list.");
    return 3;
  }
  CHECK(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
  AUDIOCLIENT_ACTIVATION_PARAMS params{};
  params.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
  params.ProcessLoopbackParams = {
      target ? target : GetCurrentProcessId(),
      target ? PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE
             : PROCESS_LOOPBACK_MODE_EXCLUDE_TARGET_PROCESS_TREE};
  PROPVARIANT pv{};
  pv.vt = VT_BLOB;
  pv.blob = {sizeof(params), reinterpret_cast<BYTE *>(&params)};
  auto cb = Make<CaptureHandler>();
  ComPtr<IActivateAudioInterfaceAsyncOperation> op;
  CHECK(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK,
                                    __uuidof(IAudioClient), &pv, cb.Get(),
                                    &op));
  if (WaitForSingleObject(cb->done, 8000) != WAIT_OBJECT_0)
    return 4;
  CHECK(cb->result);
  auto client = cb->client;
  WAVEFORMATEX format = {WAVE_FORMAT_PCM, 1, 16000, 32000, 2, 16, 0};
  CHECK(client->Initialize(AUDCLNT_SHAREMODE_SHARED,
                           AUDCLNT_STREAMFLAGS_LOOPBACK |
                               AUDCLNT_STREAMFLAGS_EVENTCALLBACK |
                               AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
                           0, 0, &format, nullptr));
  CHECK(client->SetEventHandle(watchers[0]));
  ComPtr<IAudioCaptureClient> capture;
  CHECK(client->GetService(IID_PPV_ARGS(&capture)));
  CHECK(client->Start());
  std::vector<BYTE> zeros;
  for (;;) {
    DWORD state = WaitForMultipleObjects(target ? 3 : 2, watchers, FALSE, 500);
    if (state == WAIT_TIMEOUT)
      continue;
    if (state != WAIT_OBJECT_0) {
      fprintf(stderr, "Selected app closed. Refresh the list and start again.");
      break;
    }
    UINT32 frames;
    for (;;) {
      CHECK(capture->GetNextPacketSize(&frames));
      if (!frames)
        break;
      BYTE *data;
      DWORD flags, n;
      CHECK(capture->GetBuffer(&data, &frames, &flags, nullptr, nullptr));
      if (flags & AUDCLNT_BUFFERFLAGS_SILENT) {
        zeros.resize(frames * 2);
        data = zeros.data();
      }
      BOOL ok = WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), data, frames * 2, &n,
                          nullptr);
      CHECK(capture->ReleaseBuffer(frames));
      if (!ok || n != frames * 2)
        return 0;
    }
  }
  client->Stop();
  return 0;
}
