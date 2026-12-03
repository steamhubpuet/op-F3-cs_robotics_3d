#pragma once
#include <stdint.h>

// Програмне усунення брязкоту: стан приймається, якщо сирий сигнал стабільний
// протягом stable_ms мілісекунд. Не залежить від Arduino API — тестується на ПК.
class Debouncer {
 public:
  explicit Debouncer(uint32_t stable_ms = 20, bool initial = false)
      : stable_ms_(stable_ms), state_(initial), last_raw_(initial), changed_at_(0) {}

  // Повертає true, якщо стабільний стан змінився саме в цьому виклику.
  bool update(bool raw, uint32_t now_ms) {
    if (raw != last_raw_) {
      last_raw_ = raw;
      changed_at_ = now_ms;
      return false;
    }
    if (raw != state_ && (uint32_t)(now_ms - changed_at_) >= stable_ms_) {
      state_ = raw;
      return true;
    }
    return false;
  }

  bool state() const { return state_; }

 private:
  uint32_t stable_ms_;
  bool state_;
  bool last_raw_;
  uint32_t changed_at_;
};
