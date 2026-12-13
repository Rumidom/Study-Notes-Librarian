# Raspberry Pi Pico Specs

## Raspberry Pi Pico 1

| Spec | Value |
| --- | --- |
| Microcontroller | RP2040 |
| CPU | Dual-core Arm Cortex-M0+ |
| Clock Speed | 125 MHz |
| Flash Memory | 2 MB QSPI |
| SRAM | 264 KB |
| Digital I/O | 26 GPIO |
| Analog Inputs | 3 (12-bit ADC) |
| PWM Channels | 16 |
| ADC Resolution | 4096 (12-bit) |
| Interrupts | 26 |
| UART | 2 |
| SPI | 2 |
| I2C | 2 |
| USB | USB 1.1 device/host |
| Operating Voltage | 3.3V |
| Input Voltage (VSYS) | 1.8V–5.5V |

## Raspberry Pi Pico 2

| Spec | Value |
| --- | --- |
| Microcontroller | RP2350 |
| CPU | Dual-core Arm Cortex-M33 / Hazard3 RISC-V (selectable) |
| Clock Speed | 150 MHz |
| Flash Memory | 4 MB QSPI |
| SRAM | 520 KB |
| Digital I/O | 26 GPIO |
| Analog Inputs | 3 (12-bit ADC) |
| PWM Channels | 16 |
| ADC Resolution | 4096 (12-bit) |
| Interrupts | 26 |
| UART | 2 |
| SPI | 2 |
| I2C | 2 |
| USB | USB 1.1 device/host |
| Operating Voltage | 3.3V |
| Input Voltage (VSYS) | 1.8V–5.5V |

## Pico W / Pico 2 W Notes

Both W variants add the Infineon CYW43439 wireless chip, connected to the microcontroller through an SPI interface operating at up to 33 MHz. The wireless interface uses internal GPIOs not brought out to the headers:

| GPIO | Function |
| --- | --- |
| GPIO23 | Wireless power-on signal |
| GPIO24 | SPI data and interrupt (IRQ) |
| GPIO25 | SPI chip select; when high, also enables reading VSYS on GPIO29 |
| GPIO29 | SPI clock, or ADC3 for measuring VSYS/3 |

## Sources
- https://devboards.info/boards/raspberry-pi-pico-2
- https://devboards.info/boards/raspberry-pi-pico
