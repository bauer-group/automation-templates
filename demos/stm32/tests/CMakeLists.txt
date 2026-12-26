include(FetchContent)
FetchContent_Declare(unity
  GIT_REPOSITORY https://github.com/ThrowTheSwitch/Unity.git
  GIT_TAG v2.7.0 GIT_SHALLOW TRUE)
FetchContent_MakeAvailable(unity)

add_executable(test_ringbuf test_ringbuf.c ../Lib/ringbuf.c)
target_include_directories(test_ringbuf PRIVATE ../Lib)
target_link_libraries(test_ringbuf PRIVATE unity)

# Makes the program write the data that the template turns into the coverage report
target_compile_options(test_ringbuf PRIVATE --coverage)
target_link_options(test_ringbuf PRIVATE --coverage)

add_test(NAME ringbuf COMMAND test_ringbuf)
