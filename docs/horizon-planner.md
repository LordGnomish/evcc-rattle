# The planner

The planner looks at the next day or two. It says when the car should charge and when the battery should fill up
or help, so that electricity costs less. It is a program in Python:
[simulator/horizon_reference.py](../simulator/horizon_reference.py). The [front page](../README.md) shows how to start it.

## What goes in

One file with made-up values. [examples/horizon.synthetic.json](../examples/horizon.synthetic.json) shows every field.

- Time is cut into equal steps of 15, 30 or 60 minutes, for 24 to 48 hours in all.
  The steps follow world time (UTC), so the change to summer time does not disturb them.
- Each step has the power of the sun, the power that the house needs, the limit for the car,
  and the prices for buying and selling.
- For the whole time there are the limits of the house and the grid, and the size and the losses of the battery.
  The file also says how much energy the car needs, and by when.

The planner refuses a file that does not say `"synthetic": true`, which means made-up.
It also refuses a file in which a field is missing or unknown.

## How it decides

It makes these plans and takes the cheapest one:

- The car charges at once. The battery does nothing.
- The car charges when the sun gives more than the house needs, or when electricity is cheap.
- The car does the same. The battery also fills up, when that pays off later.

This is a simple way. There can be a cheaper plan that it does not find.

Every plan keeps to these rules:

- It never goes over a limit of the house, the grid, the battery or the car.
- The car has its energy in time.
- At the end the battery holds at least as much as at the start. So no plan looks cheap because it empties the battery.
- The battery gives no power while the car charges.
- Numbers are rounded to the careful side: use goes up, sun and limits go down.

## What comes out

The answer has a `status`:

- `feasible`: there is a plan. `selected` is its name, and `plan` has every step.
  `comparison_cost_nano_eur` has the cost of each plan that it made, in billionths of a euro.
  `savings_vs_baseline_nano_eur` says how much cheaper the plan is than charging the car at once.
- `infeasible`: it finds no plan that keeps to the limits. `reasons` says why.
- `blocked`: planning is not allowed now. For example, the house is cut off from the grid, or a price is too old.

## What it leaves out

The plans are not for a real home. The planner knows nothing about these things:

- the single phases of the house connection
- the least power that a car needs to charge
- the wear of the battery
- fees for peak power
- how sure a forecast is

## The exact checkers

For very small cases there is a second opinion: the programs in [simulator/](../simulator/) whose names end with
`_oracle_reference.py`. Each one looks at one question, such as negative prices or the reserve of the battery.
Most of them try every possible plan, so they know the cheapest one for sure. They do not use the code of the planner.

No test compares the planner with them yet. The tests call their examples F1, F2 and so on.
The [records](records/) explain these names, in the page about the bounded oracle spec.
