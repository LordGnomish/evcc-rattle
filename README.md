# evcc-rattle

## What it is

The rules for energy at home, written in Rattle, in the place of evcc.
A project of its own, with a twin in Blood ([evcc-blood](https://github.com/LordGnomish/evcc-blood)).
It is ready when it does the work of evcc in a real home. Today it is research and moves nothing.
Nobody should connect it to a device today.

- A rule answers a question: May the car charge now? How much power may it take?
- [evcc](https://github.com/evcc-io/evcc) is a program that controls how an electric car charges at home.
- [Rattle](https://github.com/anthropics/rattle) and Blood are programming languages. A rule in Rattle can also say
  what it promises. Another program, the compiler, checks a proof that the rule keeps this promise.
  The authors of Rattle call it a research preview that is not for production, so not for real use.

## What works today

- Rules, written in Rattle. They say how much power the car and the battery may take.
- A planner. It reads prices, sunshine and what the house needs, for a day or two.
  It says when the car and the battery should charge.
- A server for AI programs. They can ask it whether a plan stays within the limits.
- Decoders. They turn the raw answers of some devices into values.
- Checkers for very small cases. They can try every possible plan and so find the cheapest one.

Only the rules are written in Rattle, the rest is written in Python. All data is made up.
Tests try all of this. They run on GitHub for every change that somebody proposes.

## How to try it

You need Python 3.10 or newer, and no network. Download the files, open a terminal in their folder and type:

```sh
python3 simulator/horizon_reference.py --config examples/horizon.synthetic.json | python3 -m json.tool
```

This plans one made-up day. The last lines name the plan that it chose. They also say how much cheaper
this plan is than charging the car at once, in billionths of a euro.

```sh
python3 tests/test_prototype.py
```

This tries the rules for the car, the battery and the ventilation with many values.
`OK` at the end means that every answer was right.

## What is not there yet

- Tested means: a test tried a rule with many values. This is done only for the rules in [src/lib.rt](src/lib.rt).
- Compiled means: the compiler accepts a rule. No check here has shown this yet.
- Proved means: the compiler checked that a rule keeps its promise for every value. Nothing here is proved yet.
- Devices: no part can talk to a device, measure something or switch something.
- Real data: there are no real prices and no real weather forecast.
- More rules, and small programs for the Rattle compiler, wait in a draft:
  [pull request 15](https://github.com/LordGnomish/evcc-rattle/pull/15).

## Where to read on

- [How the parts fit together](docs/architecture.md), with the rules and the server
- [The planner](docs/horizon-planner.md) and the checkers
- [Reading devices](docs/adapters.md), with the documents of the makers
- [Security checks](security/README.md)
- [Records](docs/records/): each one belongs to one day and is not changed later

## How to take part

[CONTRIBUTING.md](CONTRIBUTING.md) says how to add a device and how to run all tests. You need no device for that.
Use made-up data only. Never send an address, a password or a measured value of a real home.

## Licence

[Apache-2.0](LICENSE). The project does not belong to SMA, evcc, Tesla or any maker of a device.
It does not belong to Anthropic either, the authors of Rattle. It is made with the help of AI.
