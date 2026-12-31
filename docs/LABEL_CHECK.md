# Label check

A contract finds labels that are impossible. The label check looks for labels that are possible and probably wrong: a spam message filed as
normal, a mushroom that exchanged its label with the next row.

It runs only when asked: *Look for wrong labels* in a full analysis, or `"config": {"target_column": "…", "check_labels": true}` in the API.

## How it works

1. **Learn.** Two forests (extremely randomised trees and a random forest, 200 trees each) learn the label from the other columns. Text columns
   also go to a logistic regression on words. Five folds, so that every row is judged by models that have not seen it. Date columns are left out.
2. **Test itself.** The check swaps 5% of the labels between rows in a copy and repeats step 1. It counts how many of the rows that now look
   wrong are the swapped ones.
3. **Decide how far to trust itself.**

   | Of the rows that look wrong in the test | Answer | What the gate does |
   |---|---|---|
   | 40% or more were swapped | **reliable** | warns, or what the policy says for *Labels that are probably wrong* |
   | 20% to 40% | **hint** | lists the rows, never warns or blocks |
   | fewer, or fewer than 3 swapped rows found | **none** | names nobody and says why |

4. **Turn surprise into a chance.** For each row: how likely the models find the given label and the best other one, how common both labels are,
   how often models and labels agree, and the result of the test. A logistic model with fixed numbers makes a probability of it. Rows from 50% are listed.

Everything is seeded: the same data gives the same answer. Above 10,000 rows the models learn from a random 10,000 and judge all rows.

The check needs 100 rows, at least two labels that occur 10 times, and at most 200 different labels. Otherwise it says why it did not run.

## How well it works

The fixed numbers were chosen on 17 public datasets (adult, breast_cancer_wisconsin_diagnostic, bupa, cars, churn, contraceptive_method,
credit_approval_germany, dna, haberman, horse_colic_outcome, irish, magic, movement_libras, nursery, saheart, titanic, wine_quality_white) and then
frozen. The table is from **19 others**, 16 tables and 3 text collections, up to 2,000 rows each. It is the code that ships, run by
`python -m benchmarks.labels`; all single results are in [`benchmarks/results/labels.json`](../benchmarks/results/labels.json).

"Swapped" means that pairs of rows exchanged their labels. "Confusable" means that a label became the one it is easiest to mistake it for, which is
harder. Precision: share of the named rows that were damaged. Recall: share of the damaged rows that were named.

| Answer of the check | Damage | Datasets | Precision | Recall |
|---|---|--:|--:|--:|
| reliable | 5% swapped | 12 | 95.7% (709 of 741) | 87.1% (709 of 814) |
| reliable | 2% swapped | 14 | 86.2% (305 of 354) | 74.4% (305 of 410) |
| reliable | 5% confusable | 13 | 92.1% (660 of 717) | 72.4% (660 of 912) |
| hint | 5% swapped | 6 | 83.3% (105 of 126) | 24.4% (105 of 430) |
| hint | 2% swapped | 5 | 55.4% (31 of 56) | 31.0% (31 of 100) |
| hint | 5% confusable | 4 | 65.8% (25 of 38) | 17.0% (25 of 147) |
| none | any | 1 to 2 | nobody named | 0% |

On **undamaged** data it named 80 of 25,185 labels (0.3%). All of them count as mistakes here, although public datasets hold real label errors too.

The datasets used for tuning were harder on average. There, each scored with numbers fitted on the other 16, the reliable group reached 94% precision
and 60% recall at 5%. Expect your data to lie somewhere between.

## What else was tried

Gradient boosting, a support vector machine, nearest neighbours, logistic regression, a small neural network and learning a second time without the suspects, on 41 public
tables. The best mixture, forests with a support vector machine, was then fitted and compared on 57 tables, each judged with numbers from the others:

| | F1, 5% swapped | F1, 2% swapped | Named on undamaged data |
|---|--:|--:|--:|
| Shipped | 0.663 | 0.624 | 0.49% |
| With a support vector machine | 0.661 | 0.655 | 0.40% |

These 57 tables include many small and hard ones, so the level is lower than in the table above. The gain did not justify a second kind of model.

## What it does not find

**Systematic errors.** When a whole group of rows is called by the wrong name, that name is the pattern the models learn. The public Seattle
weather table is a real case: its publisher later changed 391 of 1,461 labels, mostly foggy days into rainy ones. The check tests itself there, gets
18%, and names nobody. An earlier version without that test named 66 rows, of which 8 were right.

A person finds them quickly, and [DataTrail](https://github.com/LakshanGA-DEV/Datatrail) then learns from the corrections and finds the rest.

Such errors are also found by a rule (`if precipitation > 0 then weather != 'sun'`) or by comparing with a version you trust (`matches_reference`), see
[DATA_CONTRACTS.md](DATA_CONTRACTS.md).

**Numbers.** The check is for categories, not for measured values.

It never changes data. It lists rows for a person to look at.
