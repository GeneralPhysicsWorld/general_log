# ----------------------------------------------------------------------------------------------------------------------
# general_log: the header-only C++20 logger and its test.
#
# The Python package lives in python/ and installs with pip. The C++ header is separate and installs on its own. As a
# subproject, link the INTERFACE target general_log::general_log. At top level, cmake -S . -B build/cpp && cmake --build
# build/cpp && ctest --test-dir build/cpp runs the test, and cmake --install build/cpp --prefix <prefix> installs
# include/general_log and a CMake package so that find_package(general_log) defines the same target.
# ----------------------------------------------------------------------------------------------------------------------
# Author          : Maks Kliczkowski
# File            : CMakeLists.txt
# ----------------------------------------------------------------------------------------------------------------------

cmake_minimum_required(VERSION 3.23)
project(general_log VERSION 2.1.0 LANGUAGES CXX)

include(GNUInstallDirs)

# ----------------------------------------------------------------------------------------------------------------------
# Header-only library
# ----------------------------------------------------------------------------------------------------------------------

add_library(general_log INTERFACE)
add_library(general_log::general_log ALIAS general_log)
target_include_directories(general_log INTERFACE
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/cpp/include>
    $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)
target_compile_features(general_log INTERFACE cxx_std_20)

# Top level only: run the C++ test against the header, and install the header and the CMake package. A subproject builds
# and installs nothing on its own.
if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    enable_testing()
    add_executable(general_log_tests cpp/tests/log.cpp)
    target_link_libraries(general_log_tests PRIVATE general_log)
    target_compile_options(general_log_tests PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME log COMMAND general_log_tests)

    include(CMakePackageConfigHelpers)
    set(GENERAL_LOG_CMAKE_DIR ${CMAKE_INSTALL_LIBDIR}/cmake/general_log)

    install(TARGETS general_log EXPORT general_log_targets)
    install(DIRECTORY cpp/include/general_log DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
    install(EXPORT general_log_targets NAMESPACE general_log:: FILE general_logTargets.cmake DESTINATION ${GENERAL_LOG_CMAKE_DIR})

    configure_package_config_file(cmake/general_logConfig.cmake.in ${CMAKE_CURRENT_BINARY_DIR}/general_logConfig.cmake
        INSTALL_DESTINATION ${GENERAL_LOG_CMAKE_DIR})
    write_basic_package_version_file(${CMAKE_CURRENT_BINARY_DIR}/general_logConfigVersion.cmake
        COMPATIBILITY SameMinorVersion ARCH_INDEPENDENT)
    install(FILES ${CMAKE_CURRENT_BINARY_DIR}/general_logConfig.cmake ${CMAKE_CURRENT_BINARY_DIR}/general_logConfigVersion.cmake
        DESTINATION ${GENERAL_LOG_CMAKE_DIR})
endif()

# ----------------------------------------------------------------------------------------------------------------------
#! EOF
# ----------------------------------------------------------------------------------------------------------------------