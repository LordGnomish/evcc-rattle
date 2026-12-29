# Reading devices

evcc-rattle does not talk to a device. But it can already understand some answers, once somebody has them.
This page says which ones, and where the facts about the devices come from.

A decoder takes the raw answer of a device and says what it means. The decoders are written in Python, in
[simulator/adapter_reference.py](../simulator/adapter_reference.py). The tests give them made-up answers only.

The same ideas are written down as rules in Rattle, in [src/adapters.rt](../src/adapters.rt).
No test runs these rules yet.

## Questions and answers

Many devices speak Modbus. It is a simple language for machines: one asks for the value with a certain number,
the other one answers. The decoder checks that the answer belongs to the question and that it is complete.
It refuses everything else. It knows the two ways to read a value, and no way to write one.

## Kinds of devices

The code has one example of each kind. The documents of the makers are the source of the facts.

- Inverter with a battery: the decoder turns raw numbers into values and knows the sign for "no value".
  It does not know which number holds the power or the charge level, so it always says that they are not available.
  Source: [SMA, Modbus](https://files.sma.de/downloads/SMAModbus-ennexOS-TI-en-14.pdf).
- Charger for electric cars: it reads whether a car is plugged in, whether it charges, the power, and the
  version of the software.
  Source: [go-e, values for Modbus](https://github.com/goecharger/go-eCharger-API-v2/blob/main/modbus-en.md).
- Heat pump: the maker names a value for the electric power. How this value is written is not confirmed,
  so the decoder always says that it is not available.
  Sources: [iDM, technical document](https://www.idm-energie.at/wp-content/uploads/2021/04/tu_en_812584_myiDM_energy-Navigator-2.0.pdf),
  [iDM, changing prices, in German](https://www.idm-energie.at/wp-content/uploads/2021/04/tu_de_812184_myiDMenergy_PV_Variable-Stromtarife_Navigator-2.0-2.pdf#page=15),
  [iDM, building control, in German](https://www.idm-energie.at/wp-content/uploads/2021/04/iDM-Schnittstelle-GLT.pdf).
- Ventilation: it reads whether the connection works.
  Sources: [Zehnder, the product](https://www.zehnder-systems.de/de/zuhause-profi/produkte-zubehoer/produkte-wohnraumlueftung/steuerungen-und-sensoren/schnittstelle/zehnder-comfoconnect-pro),
  [Zehnder, list of values, handed out by another company](https://devicelib.my-gekko.com/download_docu.php?ext=pdf&fname=Zehnder_CSY_ComfoConnect-Pro_TES_CH-de.pdf&id_pk=734).
- Electric car: it takes the charge level, but only if it is known which car it is and if the value is new enough.
  Sources: [Tesla, list of values](https://developer.tesla.com/docs/fleet-api/fleet-telemetry/available-data),
  [Tesla, questions to a car](https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-endpoints).

## What holds for every kind

- A missing value is never read as zero.
- An answer that makes no sense is refused. It is not corrected.
- A car that is plugged in does not tell which car it is.

[CONTRIBUTING.md](../CONTRIBUTING.md) says how to add a device.
