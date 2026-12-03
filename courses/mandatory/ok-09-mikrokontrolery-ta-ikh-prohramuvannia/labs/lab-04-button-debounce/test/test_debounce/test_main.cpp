#include <unity.h>
#include <debounce.h>

void setUp() {}
void tearDown() {}

void test_bounce_is_ignored() {
  Debouncer d(20);
  // брязкіт 0-1-0-1 протягом 10 мс не повинен змінити стан
  TEST_ASSERT_FALSE(d.update(true, 0));
  TEST_ASSERT_FALSE(d.update(false, 3));
  TEST_ASSERT_FALSE(d.update(true, 6));
  TEST_ASSERT_FALSE(d.update(true, 10));
  TEST_ASSERT_FALSE(d.state());
}

void test_stable_press_is_accepted() {
  Debouncer d(20);
  d.update(true, 0);
  TEST_ASSERT_FALSE(d.update(true, 19));
  TEST_ASSERT_TRUE(d.update(true, 20));
  TEST_ASSERT_TRUE(d.state());
  TEST_ASSERT_FALSE(d.update(true, 40));  // повторної події немає
}

void test_release_after_press() {
  Debouncer d(10);
  d.update(true, 0);
  d.update(true, 10);
  d.update(false, 100);
  TEST_ASSERT_TRUE(d.update(false, 110));
  TEST_ASSERT_FALSE(d.state());
}

void test_millis_overflow() {
  Debouncer d(20);
  d.update(true, 0xFFFFFFF0u);
  TEST_ASSERT_TRUE(d.update(true, 0x00000010u));  // переповнення millis()
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_bounce_is_ignored);
  RUN_TEST(test_stable_press_is_accepted);
  RUN_TEST(test_release_after_press);
  RUN_TEST(test_millis_overflow);
  return UNITY_END();
}
