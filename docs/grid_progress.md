# Grid progress

Dated snapshots from `python scripts/grid_status.py --save`. Dollar figures are estimates (tokens x public paid price).

## 2026-12-19 00:49 Central Standard Time

```
Grid (gemini-3.5-flash-lite, DuckDB, prompt p1): 224/800 runs done, 576 left
LLM requests today (Pacific day): 448 used, 2 left of 450
Avg calls per run: 1.98  ->  about 2.5 days left
Runs with an error: 2

Accuracy so far by level and reasoning (est. $ = estimate, scan = BigQuery dry run):
  level think     n  right      %  avg tok  avg est $  scan MB
  L0    off      34      4   11.8      702   0.000371     70.9
  L0    on       26      5   19.2     2841   0.005693     78.8
  L1    off      26      6   23.1     2509   0.000932     60.5
  L1    on       26     19   73.1     4832   0.006870     84.6
  L2    off      26     24   92.3     3570   0.001322     57.9
  L2    on       26     25   96.2     4946   0.005044     55.6
  L3    off      34     32   94.1     3845   0.001393     58.0
  L3    on       26     23   88.5     5382   0.005238     50.2
```

## 2026-12-20 13:55 Central Standard Time

```
Grid (gemini-3.5-flash-lite, DuckDB, prompt p1): 692/800 runs done, 108 left
LLM requests today (Pacific day): 448 used, 2 left of 450
Avg calls per run: 1.91  ->  about 0.5 days left
Runs with an error: 9

Accuracy so far by level and reasoning (est. $ = estimate, scan = BigQuery dry run):
  level think     n  right      %  avg tok  avg est $  scan MB
  L0    off      88     16   18.2      685   0.000366     84.9
  L0    on       87     24   27.6     2947   0.006007     91.2
  L1    off      86     31   36.0     2487   0.000946     83.9
  L1    on       86     69   80.2     5014   0.007320    105.2
  L2    off      86     83   96.5     3508   0.001298     63.3
  L2    on       86     84   97.7     5064   0.005356     55.7
  L3    off      87     83   95.4     3839   0.001392     60.5
  L3    on       86     81   94.2     5379   0.005251     52.0
```
