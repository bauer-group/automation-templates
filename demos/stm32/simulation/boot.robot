*** Settings ***
Documentation     Boots the finished ELF file on a simulated STM32F407 Discovery board.
...               The template sets ELF, VERSION and BUILD.
Test Setup        Renode Test Setup
Test Teardown     Renode Test Teardown

*** Variables ***
${ELF}            ${EMPTY}
${VERSION}        ${EMPTY}

*** Test Cases ***
Boots And Reports Its Version
    Execute Command             mach create
    Execute Command             machine LoadPlatformDescription @platforms/boards/stm32f4_discovery-kit.repl
    Execute Command             sysbus LoadELF @${ELF}
    Create Terminal Tester      sysbus.usart2
    Start Emulation
    # The timeouts are seconds of simulated time. Before its first line, the firmware switches the
    # clock to the crystal and the PLL.
    Wait For Line On Uart       demo ${VERSION}       timeout=5
    # A = in the text would be read as a named argument
    Wait For Line On Uart       DEMO_READY count.5    timeout=5    treatAsRegex=true
    Wait For Line On Uart       tick                  timeout=5
