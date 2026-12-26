/* Only for the static analysis, see zephyr-preprocess in firmware_zephyr.py. The compiler reads this
 * file before each file of the project, and cppcheck reads the result. No firmware contains it.
 *
 * Each LOG_…() of Zephyr becomes a line with some hundred thousand characters, in which cppcheck
 * reports syntax errors or needs hours. Here such a call is what it means to the project: a call with
 * a format and arguments.
 */
#include <zephyr/logging/log.h>

#undef Z_LOG_MSG_CREATE
#define Z_LOG_MSG_CREATE(_try_0cpy, _mode, _domain_id, _source, _level, _data, _dlen, ...)                             \
	do {                                                                                                           \
		(_mode) = 0;                                                                                           \
		(void)(_data);                                                                                         \
		z_log_printf_arg_checker(__VA_ARGS__);                                                                 \
	} while (0)
