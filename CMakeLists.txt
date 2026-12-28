cmake_minimum_required(VERSION 3.20)
project(pocket_native_gc LANGUAGES C CXX ASM)
set(GC_BACKEND ON CACHE BOOL "" FORCE)
set(GC_FRONTEND ON CACHE BOOL "" FORCE)
set(STARLET_GLES ON CACHE BOOL "" FORCE)
set(GC_TESTS ON CACHE BOOL "" FORCE)
add_subdirectory(upstream)
enable_testing()
add_executable(pocket-native-gc src/main.cpp)
target_link_libraries(pocket-native-gc PRIVATE gcrt_frontend)
set_target_properties(pocket-native-gc PROPERTIES ENABLE_EXPORTS ON)

# Build only the pinned Starlet fake-GLES renderer tests, sharing the existing
# object library, without enabling all unrelated Starlet test targets.
if(GC_TESTS AND TARGET starlet_gx_gles_objects)
    set(STARLET_GX_TEST_DIR "${CMAKE_CURRENT_SOURCE_DIR}/upstream/third_party/starlet/tests/gx")
    add_executable(pngc_starlet_renderer_tests
        "${STARLET_GX_TEST_DIR}/gles/renderer_tests.cpp"
        "${STARLET_GX_TEST_DIR}/gles/fake_gles.cpp")
    target_include_directories(pngc_starlet_renderer_tests PRIVATE
        "${STARLET_GX_TEST_DIR}" "${STARLET_GLES_INCLUDE_DIR}")
    target_link_libraries(pngc_starlet_renderer_tests PRIVATE starlet_gx_gles_objects)
    add_test(NAME pngc_starlet_renderer COMMAND pngc_starlet_renderer_tests)
    set_tests_properties(pngc_starlet_renderer PROPERTIES TIMEOUT 120)
endif()
