/* Demo for the STM32F407 Discovery board: reports its version on USART2 (PA2, 115200 baud).
 *
 *   demo 1.4.0
 *   DEMO_READY count=5
 */
#include <string.h>

#include "ringbuf.h"
#include "stm32f4xx_hal.h"

static UART_HandleTypeDef huart2;

static void Error_Handler(void)
{
    __disable_irq();
    for (;;) {
    }
}

void SysTick_Handler(void)
{
    HAL_IncTick();
}

/* 168 MHz from the 8 MHz crystal, the usual setting for this chip */
static void SystemClock_Config(void)
{
    __HAL_RCC_PWR_CLK_ENABLE();
    __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

    RCC_OscInitTypeDef osc = {
        .OscillatorType = RCC_OSCILLATORTYPE_HSE,
        .HSEState = RCC_HSE_ON,
        .PLL.PLLState = RCC_PLL_ON,
        .PLL.PLLSource = RCC_PLLSOURCE_HSE,
        .PLL.PLLM = 8,
        .PLL.PLLN = 336,
        .PLL.PLLP = RCC_PLLP_DIV2,
        .PLL.PLLQ = 7,
    };
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
        Error_Handler();
    }

    RCC_ClkInitTypeDef clocks = {
        .ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2,
        .SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK,
        .AHBCLKDivider = RCC_SYSCLK_DIV1,
        .APB1CLKDivider = RCC_HCLK_DIV4,
        .APB2CLKDivider = RCC_HCLK_DIV2,
    };
    if (HAL_RCC_ClockConfig(&clocks, FLASH_LATENCY_5) != HAL_OK) {
        Error_Handler();
    }
}

/* Called by HAL_UART_Init */
void HAL_UART_MspInit(UART_HandleTypeDef *huart)
{
    (void)huart; /* the demo has only one UART */
    __HAL_RCC_USART2_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    GPIO_InitTypeDef pins = {
        .Pin = GPIO_PIN_2 | GPIO_PIN_3,
        .Mode = GPIO_MODE_AF_PP,
        .Speed = GPIO_SPEED_FREQ_LOW,
        .Alternate = GPIO_AF7_USART2,
    };
    HAL_GPIO_Init(GPIOA, &pins);
}

static void MX_USART2_UART_Init(void)
{
    huart2.Instance = USART2;
    huart2.Init.BaudRate = 115200;
    huart2.Init.WordLength = UART_WORDLENGTH_8B;
    huart2.Init.StopBits = UART_STOPBITS_1;
    huart2.Init.Parity = UART_PARITY_NONE;
    huart2.Init.Mode = UART_MODE_TX_RX;
    if (HAL_UART_Init(&huart2) != HAL_OK) {
        Error_Handler();
    }
}

static void print(const char *text)
{
    (void)HAL_UART_Transmit(&huart2, (const uint8_t *)text, (uint16_t)strlen(text), 100);
}

int main(void)
{
    HAL_Init();
    SystemClock_Config();
    MX_USART2_UART_Init();

    /* The simulator test compares this line with the version of the build */
    print("demo " FIRMWARE_VERSION "\r\n");

    ringbuf_t buffer;
    ringbuf_init(&buffer);
    for (uint8_t i = 0; i < 5; i++) {
        (void)ringbuf_push(&buffer, i);
    }
    const char count[] = {(char)('0' + ringbuf_count(&buffer)), '\0'};
    print("DEMO_READY count=");
    print(count);
    print("\r\n");

    for (;;) {
        HAL_Delay(1000);
        print("tick\r\n");
    }
}
