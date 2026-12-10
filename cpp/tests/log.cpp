/**
 * @file log.cpp
 * @brief Checks the C++ logger: the line format of the Python logger, the level filter, the indentation and the level names.
 *
 * The exit status is the number of failed checks, at most 255.
 *
 * -----------------------------------------------
 * Author          : Maks Kliczkowski
 * File            : cpp/tests/log.cpp
 * -----------------------------------------------
 */

#include <general_log/log.hpp>

#include <algorithm>
#include <iostream>
#include <regex>
#include <sstream>
#include <string>

namespace gl = general_log;

namespace {

int failed = 0;

/**
 * @brief Records a failed check.
 * @param condition The condition that must hold.
 * @param what The description printed when it fails.
 */
void check(bool condition, const std::string& what)
{
    if (condition)
        return;
    ++failed;
    std::cerr << "FAILED: " << what << "\n";
}

/**
 * @brief A line has the time stamp "dd_mm_yyyy_HH-MM-SS", the level in brackets, the indentation and the message.
 */
void check_line_format()
{
    std::ostringstream out;
    gl::Logger logger(out, gl::Level::Info);
    logger.info("energy = -1.5");
    logger.warning("not converged", 2);

    const std::regex info_line(R"(\d{2}_\d{2}_\d{4}_\d{2}-\d{2}-\d{2} \[INFO\] energy = -1\.5\n)");
    const std::regex warning_line(R"(\d{2}_\d{2}_\d{4}_\d{2}-\d{2}-\d{2} \[WARNING\] \t\t->not converged\n)");
    std::istringstream lines(out.str());
    std::string first;
    std::string second;
    std::getline(lines, first);
    std::getline(lines, second);
    check(std::regex_match(first + "\n", info_line), "an INFO line has the format of the Python logger, got: " + first);
    check(std::regex_match(second + "\n", warning_line), "a WARNING line at lvl 2 has two tabs and ->, got: " + second);
}

/**
 * @brief A message below the level of the logger is dropped, and set_level changes the level.
 */
void check_level_filter()
{
    std::ostringstream out;
    gl::Logger logger(out, gl::Level::Warning);
    logger.debug("hidden");
    logger.info("hidden");
    logger.error("shown");
    check(out.str().find("hidden") == std::string::npos, "DEBUG and INFO are dropped at level WARNING");
    check(out.str().find("[ERROR] shown") != std::string::npos, "ERROR is written at level WARNING");

    logger.set_level(gl::Level::Debug);
    logger.debug("now shown");
    check(out.str().find("[DEBUG] now shown") != std::string::npos, "DEBUG is written after set_level(Debug)");
    check(logger.level() == gl::Level::Debug, "level() returns the level set");
}

/**
 * @brief Level names parse by name or first letter, in any case. Unknown and empty texts give INFO, as in Python.
 */
void check_parse_level()
{
    check(gl::parse_level("warning") == gl::Level::Warning, "\"warning\" parses to Warning");
    check(gl::parse_level("W") == gl::Level::Warning, "\"W\" parses to Warning");
    check(gl::parse_level("debug") == gl::Level::Debug, "\"debug\" parses to Debug");
    check(gl::parse_level("ERROR") == gl::Level::Error, "\"ERROR\" parses to Error");
    check(gl::parse_level("verbose") == gl::Level::Info, "an unknown name parses to Info");
    check(gl::parse_level("") == gl::Level::Info, "an empty text parses to Info");
    check(gl::print_tab(0).empty(), "print_tab(0) is empty");
    check(gl::print_tab(1) == "\t->", "print_tab(1) is one tab and ->");
}

}  // namespace

/**
 * @brief Runs the checks.
 * @return The number of failed checks, at most 255.
 */
int main()
{
    check_line_format();
    check_level_filter();
    check_parse_level();
    std::cout << (failed == 0 ? "all log checks passed" : "some log checks failed") << "\n";
    return std::min(failed, 255);
}

// -----------------------------------------------
//! EOF
// -----------------------------------------------
