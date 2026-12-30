"""The kinds of fact a definition can hold.

Each kind has a sentence and a list of fields. The plain text and the ontology are both
written from these, and both can be read back into them. That is how the tests check
that the two formats hold the same facts.

Field types:  ref  another definition    col  a table.column    tab  a table
              vals a list of values       num  a number          txt  words
"""

KINDS = {
    "is_a_thing": ("Something you count, one per `{key}`.", dict(key="col")),
    "is_an_amount": ("An amount in US dollars.", {}),
    "is_a_quantity": ("A number of units.", {}),
    "owner": ("Owned by {team}.", dict(team="txt")),
    "kind_of": ("A kind of {parent}.", dict(parent="ref")),
    "uses": ("Uses {part}.", dict(part="ref")),
    "uses_instead": ("Replaces {replaced} with {part}.", dict(part="ref", replaced="ref")),
    "only": ("Only where `{column}` is {values}.", dict(column="col", values="vals")),
    "leave_out": ("Leave out where `{column}` is {values}.", dict(column="col", values="vals")),
    "any_value": ("Counts whatever `{column}` is.", dict(column="col")),
    "at_least": ("`{column}` must be at least {number}.", dict(column="col", number="num")),
    "below": ("`{column}` must be below {number}.", dict(column="col", number="num")),
    "later_than": ("`{column}` must be later than `{other}`.", dict(column="col", other="col")),
    "period": ("Falls in the period of its `{column}`.", dict(column="col")),
    "first_in_period": ("Falls in the period of its earliest `{column}`.", dict(column="col")),
    "within": ("Must have a `{column}` in the last {number} {unit}.", dict(column="col", number="num", unit="txt")),
    "not_within": ("Must have no `{column}` in the last {number} {unit}.", dict(column="col", number="num", unit="txt")),
    "formula": ("Worked out as {expression}.", dict(expression="txt")),
    "add_up": ("Add up `{column}`.", dict(column="col")),
    "take_away": ("Take away `{column}`, by `{day}`.", dict(column="col", day="col")),
    "take_away_rows": ("Take away rows where `{column}` is {values}. Their amounts are stored as positive numbers.",
                       dict(column="col", values="vals")),
    "convert": ("`{column}` is in the currency named in `{currency}`. To get US dollars, multiply by `fx_rates.usd_per_unit` "
                "for that currency and the month of `{day}`. Never add up different currencies without converting.",
                dict(column="col", currency="col", day="col")),
    "in_dollars": ("`{column}` is already in US dollars.", dict(column="col")),
    "repeated_by": ("One row of `{table}` can match several rows of `{many}`, so joining them repeats it and makes counts and totals too high.",
                    dict(table="tab", many="tab")),
    "do_not_use": ("Do not use `{column}`: {reason}.", dict(column="col", reason="txt")),
    "exception": ("Exception: the rule on `{column}` that comes from {source} does not apply here.", dict(column="col", source="ref")),
    "share": ("{part} as a percentage of {whole}.", dict(part="ref", whole="ref")),
    "average": ("{total} divided by the number of {count}.", dict(total="ref", count="ref")),
}


def fact(kind, *args):
    fields = KINDS[kind][1]
    assert len(args) == len(fields), (kind, args)
    return (kind, *(tuple(a) if isinstance(a, (list, tuple)) else str(a) for a in args))


def fields(f):
    """The fields of one fact, as {name: (type, value)}."""
    return {name: (typ, value) for (name, typ), value in zip(KINDS[f[0]][1].items(), f[1:])}


def refs(f):
    return [v for t, v in fields(f).values() if t == "ref"]


def columns(f):
    return [v for t, v in fields(f).values() if t == "col"]
