/* Only for the static analysis, see zephyr-preprocess in firmware_zephyr.py. The compiler reads this
 * file before each file of the project, and cppcheck reads the result. No firmware contains it.
 *
 * Each LOG_…() of Zephyr becomes a line with some hundred thousand characters. In it cppcheck reports
 * syntax errors and conditions that are always true, or it needs hours. Here such a call is what it
 * means to the project: a call with a format and arguments.
 */
#include <zephyr/logging/log.h>

#undef Z_LOG2
#define Z_LOG2(_level, _inst, _source, ...) z_log_printf_arg_checker(__VA_ARGS__)

#undef Z_LOG_HEXDUMP2
#define Z_LOG_HEXDUMP2(_level, _inst, _source, _data, _len, ...)                                   \
	do {                                                                                       \
		(void)(_data);                                                                     \
		(void)(_len);                                                                      \
		z_log_printf_arg_checker("%s", __VA_ARGS__);                                       \
	} while (0)

/* LOG_RAW and LOG_PRINTK check their arguments themselves */
#undef Z_LOG_MSG_CREATE
#define Z_LOG_MSG_CREATE(_try_0cpy, _mode, ...) ((void)((_mode) = 0))
