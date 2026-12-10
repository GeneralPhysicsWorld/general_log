/**
 * @file log.hpp
 * @brief Console logging for C++ in the line format of the Python package: levels, a time stamp and indentation.
 *
 * A line reads "dd_mm_yyyy_HH-MM-SS [INFO] message", the format of the Python Logger, so C++ and Python output read alike. The levels
 * are DEBUG, INFO, WARNING and ERROR, with the numbers of the Python logging module. A message below the level of the logger is dropped.
 * The default level comes from the environment variable PYLOGLEVEL (a name or its first letter), and is INFO when it is unset. The
 * indentation lvl puts lvl tabs and "->" before the message, as print_tab does in Python. The C++ logger has no colors, files or tables.
 *
 * -----------------------------------------------
 * Author          : Maks Kliczkowski
 * File            : general_log/log.hpp
 * -----------------------------------------------
 */

#pragma once

#include <cctype>
#include <chrono>
#include <cstddef>
#include <cstdlib>
#include <ctime>
#include <iostream>
#include <mutex>
#include <ostream>
#include <string>
#include <string_view>

namespace general_log {

// -----------------------------------------------
// Levels and format
// -----------------------------------------------

/// The level of a message, with the numbers of the Python logging module.
enum class Level {
    Debug   = 10,
    Info    = 20,
    Warning = 30,
    Error   = 40
};

/**
 * @brief The name of a level, as the Python logger prints it.
 * @param level The level.
 * @return "DEBUG", "INFO", "WARNING" or "ERROR".
 */
inline const char* level_name(Level level)
{
    switch (level)
    {
    case Level::Debug:
        return "DEBUG";
    case Level::Warning:
        return "WARNING";
    case Level::Error:
        return "ERROR";
    case Level::Info:
        break;
    }
    return "INFO";
}

/**
 * @brief The level of a name, as coerce_level reads it in Python.
 * @param text A level name ("warning") or its first letter ("w"), in any case.
 * @return The level. An empty or unknown text gives Level::Info.
 */
inline Level parse_level(std::string_view text)
{
    // The first letter decides, which covers the full names and the shorthands alike.
    while (!text.empty() && std::isspace(static_cast<unsigned char>(text.front())))
        text.remove_prefix(1);
    if (text.empty())
        return Level::Info;
    switch (std::tolower(static_cast<unsigned char>(text.front())))
    {
    case 'd':
        return Level::Debug;
    case 'w':
        return Level::Warning;
    case 'e':
        return Level::Error;
    default:
        return Level::Info;
    }
}

/**
 * @brief The level set by the environment variable PYLOGLEVEL.
 * @return The parsed level, or Level::Info when the variable is unset.
 */
inline Level level_from_env()
{
    const char* value = std::getenv("PYLOGLEVEL");
    return value == nullptr ? Level::Info : parse_level(value);
}

/**
 * @brief The local time in the format of the Python logger, "dd_mm_yyyy_HH-MM-SS".
 * @return The time stamp.
 */
inline std::string timestamp()
{
    const std::time_t now = std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
    std::tm local{};
    localtime_r(&now, &local);
    char stamp[32];
    std::strftime(stamp, sizeof(stamp), "%d_%m_%Y_%H-%M-%S", &local);
    return stamp;
}

/**
 * @brief The indentation of a message: lvl tabs, then "->" when lvl is positive.
 * @param lvl The indentation level.
 * @return The prefix.
 */
inline std::string print_tab(int lvl)
{
    if (lvl <= 0)
        return {};
    return std::string(static_cast<std::size_t>(lvl), '\t') + "->";
}

// -----------------------------------------------
// Logger
// -----------------------------------------------

/// A logger that writes whole lines to one stream. A mutex keeps the lines of concurrent threads apart.
class Logger {
public:
    /**
     * @brief A logger on a stream.
     * @param out The stream. It must outlive the logger.
     * @param level The lowest level that is written.
     */
    explicit Logger(std::ostream& out = std::cout, Level level = level_from_env())
        : out_(&out), level_(level)
    {
    }

    /**
     * @brief Writes one message when its level is at least the level of the logger.
     * @param level The level of the message.
     * @param message The message.
     * @param lvl The indentation level.
     */
    void log(Level level, std::string_view message, int lvl = 0)
    {
        // The level test and the write run under the lock, so lines of concurrent threads do not interleave.
        const std::lock_guard<std::mutex> guard(mutex_);
        if (static_cast<int>(level) < static_cast<int>(level_))
            return;
        *out_ << timestamp() << " [" << level_name(level) << "] " << print_tab(lvl) << message << '\n';
        out_->flush();
    }

    /**
     * @brief Writes a DEBUG message.
     * @param message The message.
     * @param lvl The indentation level.
     */
    void debug(std::string_view message, int lvl = 0)
    {
        log(Level::Debug, message, lvl);
    }

    /**
     * @brief Writes an INFO message.
     * @param message The message.
     * @param lvl The indentation level.
     */
    void info(std::string_view message, int lvl = 0)
    {
        log(Level::Info, message, lvl);
    }

    /**
     * @brief Writes a WARNING message.
     * @param message The message.
     * @param lvl The indentation level.
     */
    void warning(std::string_view message, int lvl = 0)
    {
        log(Level::Warning, message, lvl);
    }

    /**
     * @brief Writes an ERROR message.
     * @param message The message.
     * @param lvl The indentation level.
     */
    void error(std::string_view message, int lvl = 0)
    {
        log(Level::Error, message, lvl);
    }

    /**
     * @brief Sets the lowest level that is written.
     * @param level The level.
     */
    void set_level(Level level)
    {
        const std::lock_guard<std::mutex> guard(mutex_);
        level_ = level;
    }

    /**
     * @brief The lowest level that is written.
     * @return The level.
     */
    Level level()
    {
        const std::lock_guard<std::mutex> guard(mutex_);
        return level_;
    }

private:
    std::ostream* out_;
    Level level_;
    std::mutex mutex_;
};

/**
 * @brief The process-wide logger on std::cout, as get_global_logger is in Python. The first call constructs it.
 * @return The logger.
 */
inline Logger& get_global_logger()
{
    static Logger logger;
    return logger;
}

}  // namespace general_log

// -----------------------------------------------
//! EOF
// -----------------------------------------------
