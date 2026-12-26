[Back to the reviewer guide](../README.md)

# Configure fields and review hints

To see how hints work, import [review-hints.csv](../examples/review-hints.csv). The first pair compares Robert with Bob, West Twenty-first with West 21st, and Westhaven with West Haven. The supplied settings show **Possible nickname**, **21 = 21st = Twenty-first** and **Possible alias**. Open cluster A to see the same checks across three records.

Go to pair 4 and open cluster B to compare `1`, `1st` and `First`. Each pairing shows **1 = 1st = First**. The rest of the street name must agree apart from case. For example, `West First` and `West 1` qualify. `East First` and `West 1` do not.

A hint explains a possible relationship between different values. For example, Rob and Bob may appear together because a list groups both under Robert. That shared link alone cannot establish that a particular person uses both names. The row stays yellow and retains its character highlights. Hints leave the source, scores, decisions and exports unchanged. They apply only to comparison fields with two different, nonempty values.

## Set the display order and labels

Edit [fields.toml](../fields.toml) on the server. Use the original column name without `_l` or `_r`. Put `order` above the field tables. Identifiers always come first. Unlisted fields follow in file order. Pairwise skips names absent from the file.

This example changes the order and labels and enables checks for a birth date. Edit existing tables in place so that each field has only one section.

```toml
order = ["surname", "first_name", "date_of_birth"]

[fields.first_name]
label = "Given name"
detect_nicknames = true
alias_file = "aliases/names.example.csv"

[fields.date_of_birth]
label = "Birth date"
date_format = "%Y-%m-%d"
detect_digit_transposition = true
detect_year_difference = true
```

Save your current decision and refresh the page to load changes. An invalid configuration produces a warning and the default field layout. If a linked CSV fails to load, the warning identifies the affected field and the other settings remain active.

## Choose checks for each field

The supplied configuration checks first and middle names for nicknames and aliases. First names also get initial and phonetic checks. `street_name` and `std_street_name` use ordinal checks, and `street_name` also checks punctuation. City, municipality and street type use linked lists.

| Setting | What the reviewer sees |
| --- | --- |
| `detect_nicknames = true` | A direct English nickname relationship in either direction from the offline `nicknames` package. A nickname hint takes precedence over a general alias hint. |
| `detect_initials = true` | An initial, optionally followed by a period, agrees with the start of a longer name. |
| `detect_phonetic_similarity = true` | Alphabetic names of at least three characters share a nonempty Metaphone code. |
| `detect_spelling_variants = true` | Alphabetic names of at least five characters start with the same letter and differ by one edit. |
| `normalize_ordinals = true` | Shows the plain number, suffixed ordinal and English ordinal word for streets 1 through 999. Incorrect suffixes such as `11st` do not qualify. |
| `ignore_spacing = true` or `ignore_punctuation = true` | Removing whitespace alone or punctuation alone explains the difference. Each check runs independently. |
| `date_format` | Two valid dates in the same year may have swapped months and days. |
| `detect_year_difference = true` | With a configured date format, the month and day agree and the years differ by one. |
| `detect_digit_transposition = true` | Two adjacent digits may have swapped places. This also works on ordinary text fields and on year digits in configured dates. |

Choose one date format per field from `%Y-%m-%d`, `%Y%m%d`, `%d/%m/%Y`, `%m/%d/%Y`, `%d-%m-%Y` or `%m-%d-%Y`. Invalid dates receive no date hints.

## Maintain aliases outside the configuration

Use the [name](../aliases/names.example.csv), [city](../aliases/cities.example.csv) and [street type](../aliases/street-types.example.csv) files as examples. Review their contents against local conventions. Store your own files in a separate directory such as `local/aliases/`.

Each UTF-8 CSV needs two columns, `canonical` and `alias`, in either order. Use one variant per row.

```csv
canonical,alias
Robert,Rob
Robert,Bob
Roberta,Bobby
```

| Field setting | How Pairwise uses the file |
| --- | --- |
| `alias_file = "local/aliases/names.csv"` | Robert, Rob and Bob form a group. Rob and Bob can receive **Possible alias**. |
| `nickname_file = "local/aliases/names.csv"` | Only direct pairs qualify for **Possible nickname**. Robert and Bob qualify. Rob and Bob do not qualify through Robert alone. |
| `abbreviation_file = "aliases/street-types.example.csv"` | Group members such as Avenue and Ave receive **Equivalent abbreviation**. |

If your settings enable `nickname_file = "local/aliases/extra-nicknames.csv"`, supply that file on the server or comment out the line until you have a list. An unavailable file produces a warning. The built-in nickname check still runs when enabled.

Set `detect_nicknames = false` to use only your own nickname file. Alias lookups ignore case and preserve punctuation and whitespace. One spelling can belong to multiple groups without combining them. For small lists, inline groups such as `aliases = [["Robert", "Rob", "Bob"]]` also work.

Paths can be relative to `fields.toml`, absolute, local `file://` URLs or direct HTTPS links. For example, set `alias_file = "https://intranet.example.org/review/cities.csv"` under both `[fields.city]` and `[fields.municipality]` to share a list. The app server must be able to read the file. Use trusted locations and keep credentials out of the configuration.

Pairwise loads each distinct link once per session. It requests the list without sending record values to the file server. Refresh to load revised lists.

## Add a rule in Python

The pair and cluster views share [review/rules.py](../review/rules.py). Register a two-string function in `SWITCHES` that returns a short hint or `None`. Use `RULES` for a factory that validates structured settings or `FILE_RULES` for a CSV lookup. Test both matching and misleading examples before enabling a new hint.
