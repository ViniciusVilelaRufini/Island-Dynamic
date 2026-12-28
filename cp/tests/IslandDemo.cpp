// Shows the lock-screen icon on the normal desktop, or renders it to a file. Registers nothing.
//   IslandDemo.exe                 plays: search, recognised, search, refused
//   IslandDemo.exe sheet out.bmp   contact sheet of fixed moments
#include "../Island.cpp"

#include <cstdio>
#include <cwchar>
#include <vector>

static int Sheet(const wchar_t* path)
{
    struct Shot { State state; float at; };
    const Shot shots[] = {
        {State::Idle, 1.0f}, {State::Scanning, 0.08f}, {State::Scanning, 0.16f}, {State::Scanning, 0.9f},
        {State::Scanning, 1.7f}, {State::Scanning, 2.5f},
        {State::Success, 0.08f}, {State::Success, 0.18f}, {State::Success, 0.36f}, {State::Success, 1.0f},
        {State::Failed, 0.07f}, {State::Failed, 0.9f},
    };
    constexpr int columns = 6, scale = 1;
    const int rows = static_cast<int>(std::size(shots)) / columns;
    const int W = kWidth * columns, H = kHeight * rows;
    std::vector<DWORD> out(static_cast<size_t>(W) * H);
    for (int i = 0; i < static_cast<int>(std::size(shots)); ++i)
    {
        Scene scene;
        const auto run = [&](State s, float seconds) {
            scene.Go(s);
            for (float t = 0; t < seconds; t += 1 / 120.0f) scene.Step(1 / 120.0f);
        };
        run(State::Idle, 1);
        if (shots[i].state == State::Success || shots[i].state == State::Failed) run(State::Scanning, 1.4f);
        run(shots[i].state, shots[i].at);
        Surface surface;
        if (!surface.Create(kWidth, kHeight) || !surface.Draw(scene, scale)) return 1;
        GdiFlush();
        const auto* px = static_cast<const BYTE*>(surface.bits);
        for (int y = 0; y < kHeight; ++y)
            for (int x = 0; x < kWidth; ++x, px += 4)
            {
                const int a = 255 - px[3];
                const DWORD b = px[0] + 0x9d * a / 255, g = px[1] + 0x7b * a / 255, r = px[2] + 0x45 * a / 255;
                out[static_cast<size_t>(i / columns * kHeight + y) * W + i % columns * kWidth + x] =
                    b | g << 8 | r << 16;
            }
    }
    BITMAPINFOHEADER info = {sizeof(info), W, -H, 1, 32, BI_RGB};
    BITMAPFILEHEADER file = {0x4D42, 0, 0, 0, sizeof(file) + sizeof(info)};
    FILE* f = nullptr;
    if (_wfopen_s(&f, path, L"wb") || !f) return 1;
    fwrite(&file, sizeof(file), 1, f);
    fwrite(&info, sizeof(info), 1, f);
    fwrite(out.data(), 4, out.size(), f);
    fclose(f);
    return 0;
}

int wmain(int argc, wchar_t** argv)
{
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    if (argc == 3 && !wcscmp(argv[1], L"sheet")) return Sheet(argv[2]);
    const struct { State state; DWORD ms; } script[] = {
        {State::Idle, 900}, {State::Scanning, 3600}, {State::Success, 1900}, {State::Idle, 900},
        {State::Scanning, 2400}, {State::Failed, 2600}, {State::Hidden, 900},
    };
    for (const auto& step : script)
    {
        Island::Set(step.state);
        Sleep(step.ms / 2);
        HWND w = FindWindowW(L"FaceHelloIsland", nullptr);
        RECT r = {};
        if (w) GetWindowRect(w, &r);
        wprintf(L"state %d: window %s at %ld,%ld size %ldx%ld\n", static_cast<int>(step.state),
                w ? L"yes" : L"no", r.left, r.top, r.right - r.left, r.bottom - r.top);
        Sleep(step.ms - step.ms / 2);
    }
    const bool gone = !FindWindowW(L"FaceHelloIsland", nullptr);
    wprintf(L"closed itself: %s\n", gone ? L"yes" : L"no");
    return gone ? 0 : 1;
}
