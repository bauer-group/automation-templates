# WHOLE_ARCHIVE keeps the tests in the program, although no code calls them.
idf_component_register(SRCS "test_ringbuf.c" PRIV_REQUIRES ringbuf unity WHOLE_ARCHIVE)
