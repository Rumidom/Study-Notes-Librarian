# 74x02 - 74LS02/74HC02 
## Quad NOR gate chip

![74x02 Pinout](</study_cards/7400 Series Chips/images/74x02_package-and-pinout.png>)

The 74×02 gives you four basic NOR gates that can be used individually.

A NOR gate is an OR gate followed by an inverter: the output is 1 (HIGH) only when **all** of its inputs are 0 (LOW). see the truth table below:

<center><img alt="nor truth table" width="200" src="/study_cards/7400 Series Chips/images/nor_truth_table.png"></center>

A NOR gate is also a universal gate, meaning that any other gate can be represented as a combination of NOR gates.

### Chip technologies 

**74HC02 - HC stands for High-speed CMOS.**
- Wide operating voltage range: 2 V to 6 V
- Wide operating temperature range: –40°C to +85°C
- Propagation delay around 15 ns

**74LS02 - LS stands for Low-Power Schottky.**
- Standard 5 V supply: 4.75 V to 5.25 V
- Operating temperature range: 0°C to 70°C
- Propagation delay around 10 ns
- Inputs Are TTL Compliant; VIH = 2 V and VIL = 0.8 V

### Datasheets
[**74HC02**](https://www.ti.com/lit/ds/symlink/sn74hc02.pdf)
[**74LS02**](https://www.ti.com/lit/ds/symlink/sn74ls02.pdf)


Sources:
https://www.ti.com/product/SN74LS02#params
https://www.build-electronic-circuits.com/7400-series-integrated-circuits/74hc02-74ls02/
https://en.wikipedia.org/wiki/NOR_logic
