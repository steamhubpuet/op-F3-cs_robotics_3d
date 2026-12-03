#include <Arduino.h>
#include <debounce.h>

constexpr uint8_t BUTTON_PIN = 2;
constexpr uint8_t LED_PIN = 13;

Debouncer button(20, false);
bool led = false;

void setup() {
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
}

void loop() {
  bool pressed = digitalRead(BUTTON_PIN) == LOW;  // INPUT_PULLUP: натиснуто = LOW
  if (button.update(pressed, millis()) && button.state()) {
    led = !led;
    digitalWrite(LED_PIN, led ? HIGH : LOW);
  }
}
