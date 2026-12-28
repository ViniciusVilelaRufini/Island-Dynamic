#include "Island.h"

#include <windows.h>
#include <d2d1.h>
#include <d2d1helper.h>
#include <dwmapi.h>
#include <wrl/client.h>
#include <algorithm>
#include <atomic>
#include <cmath>

#pragma comment(lib, "d2d1.lib")
#pragma comment(lib, "dwmapi.lib")

extern "C" IMAGE_DOS_HEADER __ImageBase;

namespace
{
using Island::State;
using Microsoft::WRL::ComPtr;
using D2D1::ColorF;
using D2D1::Matrix3x2F;
using D2D1::Point2F;

constexpr float kPi = 3.14159265f;
constexpr int kWidth = 260, kHeight = 210;  // window size at 100 % scaling
constexpr float kTop = 10.0f;
constexpr float kFailedSeconds = 1.7f;

float Clamp01(float t) { return std::clamp(t, 0.0f, 1.0f); }
float Mix(float a, float b, float t) { return a + (b - a) * t; }
float Smooth(float t) { t = Clamp01(t); return t * t * (3 - 2 * t); }
float EaseOut(float t) { return 1 - std::pow(1 - Clamp01(t), 3.0f); }

// Damped spring described the way designers do: how long it takes, and how much it bounces.
struct Spring
{
    float x = 0, v = 0, target = 0, response = 0.4f, damping = 0.8f;
    void To(float to, float r, float d) { target = to; response = r; damping = d; }
    void Step(float dt)
    {
        const float w = 2 * kPi / response;
        for (int i = 0; i < 4; ++i)  // substeps keep it stable after a slow frame
        {
            v += (w * w * (target - x) - 2 * damping * w * v) * dt / 4;
            x += v * dt / 4;
        }
    }
    bool Settled() const { return std::fabs(target - x) < 0.02f && std::fabs(v) < 0.05f; }
};

class Scene
{
public:
    State state = State::Hidden;

    Scene()
    {
        _w.x = _w.target = 40; _h.x = _h.target = 36; _r.x = _r.target = 18;
        _y.x = _y.target = -60;
        _turn.response = 0.6f; _turn.damping = 1.0f;
        _ring.response = 0.45f; _ring.damping = 0.82f;
        _red.response = 0.25f; _red.damping = 1.0f;
        _green.response = 0.3f; _green.damping = 1.0f;
    }

    void Go(State next)
    {
        if (next == state) return;
        state = next;
        _t = 0;
        const bool open = next == State::Scanning || next == State::Success || next == State::Failed;
        if (open)
        {
            _w.To(168, 0.46f, 0.72f); _h.To(168, 0.46f, 0.76f); _r.To(40, 0.46f, 0.9f); _y.To(0, 0.4f, 0.85f);
        }
        else if (next == State::Idle)
        {
            _w.To(126, 0.42f, 0.84f); _h.To(37, 0.38f, 0.92f); _r.To(18.5f, 0.38f, 1); _y.To(0, 0.45f, 0.8f);
        }
        else
        {
            _w.To(60, 0.35f, 1); _h.To(36, 0.35f, 1); _r.To(18, 0.35f, 1); _y.To(-60, 0.4f, 1);
        }
        _turn.target = next == State::Scanning ? 1.0f : 0.0f;
        _green.target = next == State::Success ? 1.0f : 0.0f;
        if (next == State::Scanning || next == State::Success || next == State::Failed)
            _red.target = next == State::Failed ? 1.0f : 0.0f;
        // Keep the final glyph while the capsule closes over it; reset before the next scan.
        if (open) _ring.target = next == State::Success ? 1.0f : 0.0f;
        if (next == State::Scanning) { _ring.x = _ring.v = 0; _red.x = _red.v = 0; _check = 0; }
    }

    // The capsule gives under the finger and springs back.
    void Press() { _w.v -= 260; _h.v -= 90; _pressed = 0.6f; }

    void Step(float dt)
    {
        _pressed -= dt;
        _t += dt;
        _phase += dt;
        for (Spring* s : {&_w, &_h, &_r, &_y, &_turn, &_ring, &_red, &_green}) s->Step(dt);
        if (state == State::Success) _check = EaseOut((_t - 0.24f) / 0.34f);
        if (state == State::Failed && _t > kFailedSeconds) Go(State::Idle);
    }

    bool Moving() const
    {
        return state == State::Scanning || _t < 1.2f || _pressed > 0 || state == State::Failed
            || !(_w.Settled() && _h.Settled() && _y.Settled());
    }
    bool Gone() const { return state == State::Hidden && _y.x < -55; }

    void Paint(ID2D1RenderTarget* rt, float scale) const
    {
        ComPtr<ID2D1Factory> factory;
        rt->GetFactory(&factory);
        ComPtr<ID2D1SolidColorBrush> brush;
        if (FAILED(rt->CreateSolidColorBrush(ColorF(0, 1), &brush))) return;
        rt->SetAntialiasMode(D2D1_ANTIALIAS_MODE_PER_PRIMITIVE);

        const float shake = state == State::Failed
            ? 11 * std::sin(_t * 34) * std::exp(-5.5f * _t) : 0;
        const float w = (std::max)(_w.x, 20.0f), h = (std::max)(_h.x, 20.0f);
        const auto place = Matrix3x2F::Translation(kWidth / 2.0f + shake, kTop + _y.x)
            * Matrix3x2F::Scale(scale, scale);
        rt->SetTransform(place);
        if (auto body = Squircle(factory.Get(), w, h, _r.x)) rt->FillGeometry(body.Get(), brush.Get());

        const float shown = Smooth((h - 78) / 70);
        if (shown <= 0) return;
        const float pulse = state == State::Success
            ? 1 + 0.07f * std::sin(Clamp01((_t - 0.2f) / 0.4f) * kPi) : 1;
        const float glyph = Mix(0.72f, 1, shown) * pulse * (std::min)(1.08f, h / 168);
        rt->SetTransform(Matrix3x2F::Scale(glyph, glyph) * Matrix3x2F::Translation(0, h / 2) * place);

        ComPtr<ID2D1StrokeStyle> round;
        factory->CreateStrokeStyle(D2D1::StrokeStyleProperties(D2D1_CAP_STYLE_ROUND, D2D1_CAP_STYLE_ROUND,
            D2D1_CAP_STYLE_ROUND, D2D1_LINE_JOIN_ROUND), nullptr, 0, &round);
        const Pen pen{rt, factory.Get(), brush.Get(), round.Get()};
        PaintFrame(pen, shown);
        PaintFace(pen, shown);
        PaintCheck(pen, shown);
    }

private:
    struct Pen
    {
        ID2D1RenderTarget* rt;
        ID2D1Factory* factory;
        ID2D1SolidColorBrush* brush;
        ID2D1StrokeStyle* round;

        template <class Draw> void Stroke(float width, Draw draw) const
        {
            ComPtr<ID2D1PathGeometry> path;
            ComPtr<ID2D1GeometrySink> sink;
            if (FAILED(factory->CreatePathGeometry(&path)) || FAILED(path->Open(&sink))) return;
            draw(sink.Get());
            sink->EndFigure(D2D1_FIGURE_END_OPEN);
            if (SUCCEEDED(sink->Close())) rt->DrawGeometry(path.Get(), brush, width, round);
        }
    };

    ColorF Tint(float alpha) const
    {
        const float r = Clamp01(_red.x), g = Clamp01(_green.x);
        ColorF c(0.96f, 0.96f, 0.97f, alpha);
        c.r = Mix(Mix(c.r, 1.00f, r), 0.19f, g);
        c.g = Mix(Mix(c.g, 0.27f, r), 0.84f, g);
        c.b = Mix(Mix(c.b, 0.23f, r), 0.29f, g);
        return c;
    }

    // Corners whose curvature eases in, instead of a circular arc glued to a straight edge.
    static ComPtr<ID2D1PathGeometry> Squircle(ID2D1Factory* factory, float w, float h, float r)
    {
        r = std::clamp(r, 1.0f, (std::min)(w, h) / 2);
        const float e = (std::min)({1.4f * r, h / 2, w / 2});
        const float k = e * (8 * 0.2929f * r / e - 1) / 3;
        const float x = w / 2;
        ComPtr<ID2D1PathGeometry> path;
        ComPtr<ID2D1GeometrySink> s;
        if (FAILED(factory->CreatePathGeometry(&path)) || FAILED(path->Open(&s))) return nullptr;
        s->BeginFigure(Point2F(-x + e, 0), D2D1_FIGURE_BEGIN_FILLED);
        s->AddLine(Point2F(x - e, 0));
        s->AddBezier({Point2F(x - k, 0), Point2F(x, k), Point2F(x, e)});
        s->AddLine(Point2F(x, h - e));
        s->AddBezier({Point2F(x, h - k), Point2F(x - k, h), Point2F(x - e, h)});
        s->AddLine(Point2F(-x + e, h));
        s->AddBezier({Point2F(-x + k, h), Point2F(-x, h - k), Point2F(-x, h - e)});
        s->AddLine(Point2F(-x, e));
        s->AddBezier({Point2F(-x, k), Point2F(-x + k, 0), Point2F(-x + e, 0)});
        s->EndFigure(D2D1_FIGURE_END_CLOSED);
        return SUCCEEDED(s->Close()) ? path : nullptr;
    }

    // Four corner brackets that grow and turn until they join into a circle.
    void PaintFrame(const Pen& pen, float alpha) const
    {
        const float m = std::clamp(_ring.x, 0.0f, 1.0f);
        const float s = 46 + _turn.x * 2.2f * std::sin(_phase * 2.4f) + 1.5f * (_ring.x - m);
        const float r = Mix(17, s, m), arm = 12.5f * (1 - m);
        D2D1_MATRIX_3X2_F base;
        pen.rt->GetTransform(&base);
        pen.brush->SetColor(Tint(alpha));
        for (int q = 0; q < 4; ++q)
        {
            pen.rt->SetTransform(Matrix3x2F::Rotation(90.0f * q + 90 * Smooth(m)) * base);
            pen.Stroke(5.2f, [&](ID2D1GeometrySink* g) {
                g->BeginFigure(Point2F(-s, -s + r + arm), D2D1_FIGURE_BEGIN_HOLLOW);
                g->AddLine(Point2F(-s, -s + r));
                g->AddArc({Point2F(-s + r, -s), D2D1::SizeF(r, r), 0,
                           D2D1_SWEEP_DIRECTION_CLOCKWISE, D2D1_ARC_SIZE_SMALL});
                g->AddLine(Point2F(-s + r + arm, -s));
            });
        }
        pen.rt->SetTransform(base);
    }

    // The features sit at different depths, so turning the head gives real parallax.
    D2D1_POINT_2F Project(float x, float y, float z) const
    {
        const float yaw = 0.50f * _turn.x * std::sin(_phase * 2.0f);
        const float pitch = 0.30f * _turn.x * std::sin(_phase * 2.0f + kPi / 2);
        const float x1 = x * std::cos(yaw) + z * std::sin(yaw);
        const float z1 = z * std::cos(yaw) - x * std::sin(yaw);
        const float y1 = y * std::cos(pitch) + z1 * std::sin(pitch);
        const float z2 = z1 * std::cos(pitch) - y * std::sin(pitch);
        const float zoom = 1 + (z2 - 14) / 260;
        return Point2F(x1 * zoom, y1 * zoom);
    }

    void PaintFace(const Pen& pen, float alpha) const
    {
        const float gone = Clamp01(_ring.x * 2.6f);
        if (gone >= 1) return;
        D2D1_MATRIX_3X2_F base;
        pen.rt->GetTransform(&base);
        const float shrink = 1 - 0.25f * gone;
        pen.rt->SetTransform(Matrix3x2F::Scale(shrink, shrink) * base);
        pen.brush->SetColor(Tint(alpha * (1 - gone)));

        const float beat = std::fmod(_phase, 3.1f);  // an occasional blink
        const float blink = _turn.x * (beat < 0.22f ? std::sin(beat / 0.22f * kPi) : 0);
        const float half = Mix(4.6f, 0.4f, Clamp01(blink));
        for (float x : {-17.5f, 17.5f})
            pen.Stroke(5.2f, [&](ID2D1GeometrySink* g) {
                g->BeginFigure(Project(x, -10 - half, 12), D2D1_FIGURE_BEGIN_HOLLOW);
                g->AddLine(Project(x, -10 + half, 12));
            });
        pen.Stroke(4.8f, [&](ID2D1GeometrySink* g) {
            g->BeginFigure(Project(1.5f, -13, 18), D2D1_FIGURE_BEGIN_HOLLOW);
            g->AddLine(Project(1.5f, 3, 25));
            g->AddQuadraticBezier({Project(1.5f, 7.5f, 25), Project(-4.5f, 7.5f, 22)});
        });
        const float sad = Clamp01(_red.x);
        pen.Stroke(5.2f, [&](ID2D1GeometrySink* g) {
            const float ends = Mix(17.5f, 24, sad), middle = Mix(30.5f, 14, sad);
            g->BeginFigure(Project(-15.5f, ends, 11), D2D1_FIGURE_BEGIN_HOLLOW);
            g->AddBezier({Project(-8, Mix(ends, middle, 0.75f), 16), Project(8, Mix(ends, middle, 0.75f), 16),
                          Project(15.5f, ends, 11)});
        });
        pen.rt->SetTransform(base);
    }

    void PaintCheck(const Pen& pen, float alpha) const
    {
        if (_check <= 0 || _ring.target < 1) return;
        const auto a = Point2F(-19.5f, 1.5f), b = Point2F(-6, 15.5f), c = Point2F(20.5f, -14.5f);
        const float ab = std::hypot(b.x - a.x, b.y - a.y), bc = std::hypot(c.x - b.x, c.y - b.y);
        const float drawn = _check * (ab + bc);
        const float first = Clamp01(drawn / ab), second = Clamp01((drawn - ab) / bc);
        pen.brush->SetColor(Tint(alpha));
        pen.Stroke(6.2f, [&](ID2D1GeometrySink* g) {
            g->BeginFigure(a, D2D1_FIGURE_BEGIN_HOLLOW);
            g->AddLine(Point2F(Mix(a.x, b.x, first), Mix(a.y, b.y, first)));
            if (second > 0) g->AddLine(Point2F(Mix(b.x, c.x, second), Mix(b.y, c.y, second)));
        });
    }

    Spring _w, _h, _r, _y, _turn, _ring, _red, _green;
    float _t = 0, _phase = 0, _check = 0, _pressed = 0;
};

// 32-bit surface with per-pixel transparency that Direct2D can draw on.
class Surface
{
public:
    bool Create(int w, int h)
    {
        _w = w; _h = h;
        BITMAPINFO info = {};
        info.bmiHeader = {sizeof(BITMAPINFOHEADER), w, -h, 1, 32, BI_RGB};
        _dc = CreateCompatibleDC(nullptr);
        _bitmap = _dc ? CreateDIBSection(_dc, &info, DIB_RGB_COLORS, &bits, nullptr, 0) : nullptr;
        if (!_bitmap) return false;
        _old = SelectObject(_dc, _bitmap);
        const auto props = D2D1::RenderTargetProperties(D2D1_RENDER_TARGET_TYPE_SOFTWARE,
            D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED), 96, 96);
        return SUCCEEDED(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, _factory.GetAddressOf()))
            && SUCCEEDED(_factory->CreateDCRenderTarget(&props, &_target));
    }
    ~Surface()
    {
        _target.Reset();
        if (_old) SelectObject(_dc, _old);
        if (_bitmap) DeleteObject(_bitmap);
        if (_dc) DeleteDC(_dc);
    }
    bool Draw(const Scene& scene, float scale)
    {
        const RECT all = {0, 0, _w, _h};
        if (FAILED(_target->BindDC(_dc, &all))) return false;
        _target->BeginDraw();
        _target->SetTransform(Matrix3x2F::Identity());
        _target->Clear(ColorF(0, 0));
        scene.Paint(_target.Get(), scale);
        return SUCCEEDED(_target->EndDraw());
    }
    HDC Dc() const { return _dc; }
    void* bits = nullptr;

private:
    int _w = 0, _h = 0;
    HDC _dc = nullptr;
    HBITMAP _bitmap = nullptr;
    HGDIOBJ _old = nullptr;
    ComPtr<ID2D1Factory> _factory;
    ComPtr<ID2D1DCRenderTarget> _target;
};

SRWLOCK g_lock = SRWLOCK_INIT;
State g_wanted = State::Hidden;
bool g_running = false;
HANDLE g_changed = nullptr;  // auto-reset event, created once and kept

std::atomic<bool> g_clicked{false}, g_pressed{false};

// Fully transparent pixels never reach here: Windows passes those clicks to what is below.
LRESULT CALLBACK WindowProc(HWND window, UINT message, WPARAM w, LPARAM l)
{
    switch (message)
    {
    case WM_MOUSEACTIVATE:
        return MA_NOACTIVATE;  // the PIN box must keep the keyboard
    case WM_LBUTTONDOWN:
        g_pressed = true;
        return 0;
    case WM_LBUTTONUP:
        g_clicked = true;
        return 0;
    case WM_CLOSE:
        return 0;
    }
    return DefWindowProcW(window, message, w, l);
}

void Run()
{
    const float scale = GetDpiForSystem() / 96.0f;
    const int w = static_cast<int>(kWidth * scale), h = static_cast<int>(kHeight * scale);
    const auto module = reinterpret_cast<HINSTANCE>(&__ImageBase);
    WNDCLASSW cls = {};
    cls.lpfnWndProc = WindowProc;
    cls.hCursor = LoadCursorW(nullptr, IDC_HAND);
    cls.hInstance = module;
    cls.lpszClassName = L"FaceHelloIsland";
    RegisterClassW(&cls);
    HWND window = CreateWindowExW(
        WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
        cls.lpszClassName, L"", WS_POPUP, (GetSystemMetrics(SM_CXSCREEN) - w) / 2, 0, w, h,
        nullptr, nullptr, module, nullptr);
    Surface surface;
    bool ok = window && surface.Create(w, h);
    if (ok) ShowWindow(window, SW_SHOWNOACTIVATE);

    Scene scene;
    LARGE_INTEGER frequency, last;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&last);
    for (;;)
    {
        MSG msg;
        while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);

        AcquireSRWLockExclusive(&g_lock);
        const State wanted = g_wanted;
        if (wanted == State::Hidden && (!ok || scene.Gone()))
        {
            g_running = false;  // decided under the lock, so a later Set starts a new thread
            ReleaseSRWLockExclusive(&g_lock);
            break;
        }
        // Failed closes itself; do not reopen it on the next frame.
        if (wanted == State::Failed) g_wanted = State::Idle;
        ReleaseSRWLockExclusive(&g_lock);

        if (!ok)
        {
            MsgWaitForMultipleObjects(1, &g_changed, FALSE, INFINITE, QS_ALLINPUT);
            continue;
        }
        if (!(wanted == State::Idle && scene.state == State::Failed)) scene.Go(wanted);

        LARGE_INTEGER now;
        QueryPerformanceCounter(&now);
        const float dt = static_cast<float>(now.QuadPart - last.QuadPart) / frequency.QuadPart;
        last = now;
        if (g_pressed.exchange(false)) scene.Press();
        scene.Step((std::min)(dt, 0.033f));
        ok = surface.Draw(scene, scale);
        POINT zero = {};
        SIZE size = {w, h};
        BLENDFUNCTION blend = {AC_SRC_OVER, 0, 255, AC_SRC_ALPHA};
        if (ok) UpdateLayeredWindow(window, nullptr, nullptr, &size, surface.Dc(), &zero, 0, &blend, ULW_ALPHA);
        if (!scene.Moving())
            MsgWaitForMultipleObjects(1, &g_changed, FALSE, 500, QS_ALLINPUT);
        else if (FAILED(DwmFlush()))
            Sleep(15);
    }
    if (window) DestroyWindow(window);
    UnregisterClassW(cls.lpszClassName, module);
}

DWORD WINAPI Thread(void*)
{
    Run();
    // The thread holds its own reference to the DLL, so LogonUI cannot unload code in use.
    FreeLibraryAndExitThread(reinterpret_cast<HMODULE>(&__ImageBase), 0);
}
}

void Island::Set(State state) noexcept
{
    AcquireSRWLockExclusive(&g_lock);
    g_wanted = state;
    if (!g_running && state != State::Hidden)
    {
        if (!g_changed) g_changed = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        HMODULE self = nullptr;
        if (g_changed && GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,
                reinterpret_cast<PCWSTR>(&__ImageBase), &self))
        {
            HANDLE thread = CreateThread(nullptr, 0, Thread, nullptr, 0, nullptr);
            if (thread) { g_running = true; CloseHandle(thread); }
            else FreeLibrary(self);
        }
    }
    if (g_changed) SetEvent(g_changed);
    ReleaseSRWLockExclusive(&g_lock);
}

bool Island::TakeClick() noexcept
{
    return g_clicked.exchange(false);
}
