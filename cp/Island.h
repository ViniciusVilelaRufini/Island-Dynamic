#pragma once

// The black capsule at the top of the sign-in screen. It only draws
// and reports clicks, knows nothing about credentials, and any failure means no icon.
namespace Island
{
enum class State { Hidden, Idle, Scanning, Success, Failed };

// Safe from any thread; returns at once. Starts and ends the drawing thread as needed.
void Set(State state) noexcept;

// True if it was clicked since the last call.
bool TakeClick() noexcept;
}
