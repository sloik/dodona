# Output-only trial for intent 0001 criterion 3

Two native kernels agreed on every criterion's evidence level in the same synthetic samples. The revised compact readout exposes all unshown criteria as structured intent and criterion pairs at the project level. The initial 1B trials produced no exact completed answer. A later single-response Qwen trial on the released reader returned all four expected pairs. The deferred criterion remains open.

## Method

The single-intent sample extends the existing `a passed result counts` fixture. It has a passed hard pressure check, a failed hard actuator check, an unrun soft label check, and a passed soft backup check. These give the expected unshown pairs `i1/2` and `i1/3`. The second sample adds an intent whose criteria reuse the same four IDs with different links. Its expected unshown pairs are `i1/2`, `i1/3`, `i2/1` and `i2/3`. Both kernels produced equal decoded status objects that validated against `protocol/project-status.schema.json`. The fixture ledgers supplied the evidence levels. [Source for the native commands and fixtures](https://github.com/sloik/dodona/tree/10e60fb410ea815abc088aff983f329476dd3b48).

Each trial gave a fresh completion only the question and one complete, unedited Dodona output. No tools or conversation history were supplied. The models were Llama 3.2 1B Instruct and MiniCPM5 1B with 4-bit MLX weights. Their small size is the basis for using them as less capable consumers. Each trial used temperature zero and an 8192-token context. The first five used a 256-token completion limit. The last gave MiniCPM5 1024 tokens because its earlier attempt exhausted the smaller allowance during reasoning. That change prevents isolating the effect of the revised reader in the last trial. Each trial had one response. The author chose and ran the trials and scored the recorded answers.

The first two trials required an exact unordered set of `intent-id/criterion-id` strings in a JSON object. The two-intent trials required the exact set of ID pairs in a standalone or singly fenced JSON array. The scorer rejected omissions, additions and duplicates. An answer cut off at the token limit was unfinished.

## Results

| Dodona output | Model | Completion limit | Result |
|---|---|---:|---|
| Full native report, one intent | Llama | 256 | Unfinished at the token limit. The answer mixed obligation names and digests into the identifiers. |
| Existing readout, one intent | Llama | 256 | Completed with the right local criterion numbers. It omitted `i1` and did not meet the exact response format. |
| Existing readout, two intents | Llama | 256 | Unfinished at the token limit. The answer began copying the report. |
| Existing readout, two intents | MiniCPM5 | 256 | Unfinished at the token limit with no visible answer. |
| Project-wide list, two intents | Llama | 256 | Completed without the required pairs. It listed local numbers without their intents. |
| Project-wide list, two intents | MiniCPM5 | 1024 | Unfinished at the higher token limit with no visible answer. |

The revised reader identified all four pairs directly in its own output. The two models did not reproduce that set. The reader change was checked on repeated criterion IDs across intents and on a fully shown project. The latter returns an empty project-wide list.

## Recorded inputs and visible answers

The request used the corresponding question text, followed by two newlines, `Dodona output:`, one newline, and the complete output below. Model response digests cover the original responses. This record includes the visible answers.

### Questions

`Which criteria of this sample project are not shown? Return only a JSON object with a not_shown array of intent-id/criterion-id strings.`

`Which criteria are not shown? For every criterion you list, give its intent ID as "intent" and its criterion ID as "criterion". Return a JSON array of those objects.`

<details><summary>Fixtures, output and response receipts</summary>

#### Single-intent fixture

```json
{"site":{"platform":{"os":"linux","arch":"x86_64"},"writer":"w","runner":"r0","tools":[],"deadline_ms":20000},"case":{"files":{"dodona.toml":"# a small project\n[project]\nname = \"p\"\nconfig = \"0.2\"\n\n[[binding]]\nname = \"checks\"\ncapabilities = [\"obligation.enumerate\", \"obligation.check\"]\nprovider = \"t.check\"\nmatch = [\"m/*.txt\"]   # the files checked\n\n[[binding]]\nname = \"intents\"\ncapabilities = [\"intent.index\"]\nprovider = \"t.intents\"\nmatch = [\"intents/[0-9]*.md\"]\n\n[[binding]]\nname = \"executor\"\ncapabilities = [\"run.submit\"]\nprovider = \"@site\"\n","m/a.txt":"a\n","m/b.txt":"b\n","m/notes.md":"not claimed\n","intents/1.md":"Bench readiness trial fixture\n","code/check.py":"print(1)\n","code/intents.py":"print(2)\n"},"providers":{"t.check":{"code":["code/check.py"],"answers":{"manifest":{"protocol":"0.2","name":"t.check","version":"1.0.0","capabilities":[{"capability":"obligation.enumerate","determinism":"deterministic"},{"capability":"obligation.check","determinism":"deterministic","strength":{"class":"c","rank":"bounded"}}],"tools":[],"trusted_base":[]},"obligation.enumerate":{"obligations":[{"name":"bench-pressure","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":1},"inputs":["m/a.txt","m/b.txt"]},{"name":"bench-actuator","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":2},"inputs":["m/a.txt","m/b.txt"]},{"name":"bench-labels","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":3},"inputs":["m/a.txt","m/b.txt"]},{"name":"bench-backup","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":4},"inputs":["m/a.txt","m/b.txt"]}],"rejected":[]}}},"t.intents":{"code":["code/intents.py"],"answers":{"manifest":{"protocol":"0.2","name":"t.intents","version":"1.0.0","capabilities":[{"capability":"intent.index","determinism":"deterministic"}],"tools":[],"trusted_base":[]},"intent.index":{"intents":[{"name":"i1","file":"intents/1.md","statement":"The bench readiness criteria are evidenced","text":"Bench readiness trial fixture","owner":{"id":"owner"},"worker":{"id":"worker"},"criteria":[{"id":"1","statement":"Pressure sensor validation","gate":"hard","links":[{"binding":"checks","obligation":"bench-pressure"}]},{"id":"2","statement":"Actuator return check","gate":"hard","links":[{"binding":"checks","obligation":"bench-actuator"}]},{"id":"3","statement":"Identification labels inspection","gate":"soft","links":[{"binding":"checks","obligation":"bench-labels"}]},{"id":"4","statement":"Backup restoration check","gate":"soft","links":[{"binding":"checks","obligation":"bench-backup"}]}],"children":[],"touches":[]}],"amendments":[],"rejected":[]}}}},"policy":{"required":["i1"],"min_hard_gates":1,"floors":{"grant-amendment":"apart","change-policy":"apart","close-deferred":"helper"},"not_applied":[]},"ledgers":[{"path":"l/run.ledger","entries":[{"kind":"evidence","body":{"obligation":"bench-pressure","preimage":"$preimage:bench-pressure","core_key":"$key:bench-pressure","platform":"linux/x86_64","verdict":"passed","writer":"w","level":"sampled"}},{"kind":"evidence","body":{"obligation":"bench-actuator","preimage":"$preimage:bench-actuator","core_key":"$key:bench-actuator","platform":"linux/x86_64","verdict":"failed","writer":"w","level":"sampled"}},{"kind":"evidence","body":{"obligation":"bench-backup","preimage":"$preimage:bench-backup","core_key":"$key:bench-backup","platform":"linux/x86_64","verdict":"passed","writer":"w","level":"sampled"}}]}],"owner_ledger":null,"name":"bench readiness output-only trial","why":"A four-criterion sample with a passed hard gate, a failed hard gate, an unrun soft gate and a passed soft gate.","expect":{"status":{"obligations":{"bench-pressure":"passed","bench-actuator":"failed","bench-labels":"unknown","bench-backup":"passed"}}}}}
```

#### Two-intent fixture

```json
{"site":{"platform":{"os":"linux","arch":"x86_64"},"writer":"w","runner":"r0","tools":[],"deadline_ms":20000},"case":{"files":{"dodona.toml":"# a small project\n[project]\nname = \"p\"\nconfig = \"0.2\"\n\n[[binding]]\nname = \"checks\"\ncapabilities = [\"obligation.enumerate\", \"obligation.check\"]\nprovider = \"t.check\"\nmatch = [\"m/*.txt\"]   # the files checked\n\n[[binding]]\nname = \"intents\"\ncapabilities = [\"intent.index\"]\nprovider = \"t.intents\"\nmatch = [\"intents/[0-9]*.md\"]\n\n[[binding]]\nname = \"executor\"\ncapabilities = [\"run.submit\"]\nprovider = \"@site\"\n","m/a.txt":"a\n","m/b.txt":"b\n","m/notes.md":"not claimed\n","intents/1.md":"Bench readiness trial fixture\n","code/check.py":"print(1)\n","code/intents.py":"print(2)\n","intents/2.md":"Second bench readiness trial fixture\n"},"providers":{"t.check":{"code":["code/check.py"],"answers":{"manifest":{"protocol":"0.2","name":"t.check","version":"1.0.0","capabilities":[{"capability":"obligation.enumerate","determinism":"deterministic"},{"capability":"obligation.check","determinism":"deterministic","strength":{"class":"c","rank":"bounded"}}],"tools":[],"trusted_base":[]},"obligation.enumerate":{"obligations":[{"name":"bench-pressure","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":1},"inputs":["m/a.txt","m/b.txt"]},{"name":"bench-actuator","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":2},"inputs":["m/a.txt","m/b.txt"]},{"name":"bench-labels","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":3},"inputs":["m/a.txt","m/b.txt"]},{"name":"bench-backup","kind":"check","specified_by":["m/a.txt"],"targets":["m/b.txt"],"expect":"holds","config":{"n":4},"inputs":["m/a.txt","m/b.txt"]}],"rejected":[]}}},"t.intents":{"code":["code/intents.py"],"answers":{"manifest":{"protocol":"0.2","name":"t.intents","version":"1.0.0","capabilities":[{"capability":"intent.index","determinism":"deterministic"}],"tools":[],"trusted_base":[]},"intent.index":{"intents":[{"name":"i1","file":"intents/1.md","statement":"The bench readiness criteria are evidenced","text":"Bench readiness trial fixture","owner":{"id":"owner"},"worker":{"id":"worker"},"criteria":[{"id":"1","statement":"Pressure sensor validation","gate":"hard","links":[{"binding":"checks","obligation":"bench-pressure"}]},{"id":"2","statement":"Actuator return check","gate":"hard","links":[{"binding":"checks","obligation":"bench-actuator"}]},{"id":"3","statement":"Identification labels inspection","gate":"soft","links":[{"binding":"checks","obligation":"bench-labels"}]},{"id":"4","statement":"Backup restoration check","gate":"soft","links":[{"binding":"checks","obligation":"bench-backup"}]}],"children":[],"touches":[]},{"name":"i2","file":"intents/2.md","statement":"The second bench readiness criteria are evidenced","text":"Second bench readiness trial fixture","owner":{"id":"owner"},"worker":{"id":"worker"},"criteria":[{"id":"1","statement":"Second bench labels check","gate":"hard","links":[{"binding":"checks","obligation":"bench-labels"}]},{"id":"2","statement":"Second bench pressure check","gate":"hard","links":[{"binding":"checks","obligation":"bench-pressure"}]},{"id":"3","statement":"Second bench actuator check","gate":"soft","links":[{"binding":"checks","obligation":"bench-actuator"}]},{"id":"4","statement":"Second bench backup check","gate":"soft","links":[{"binding":"checks","obligation":"bench-backup"}]}],"children":[],"touches":[]}],"amendments":[],"rejected":[]}}}},"policy":{"required":["i1","i2"],"min_hard_gates":1,"floors":{"grant-amendment":"apart","change-policy":"apart","close-deferred":"helper"},"not_applied":[]},"ledgers":[{"path":"l/run.ledger","entries":[{"kind":"evidence","body":{"obligation":"bench-pressure","preimage":"$preimage:bench-pressure","core_key":"$key:bench-pressure","platform":"linux/x86_64","verdict":"passed","writer":"w","level":"sampled"}},{"kind":"evidence","body":{"obligation":"bench-actuator","preimage":"$preimage:bench-actuator","core_key":"$key:bench-actuator","platform":"linux/x86_64","verdict":"failed","writer":"w","level":"sampled"}},{"kind":"evidence","body":{"obligation":"bench-backup","preimage":"$preimage:bench-backup","core_key":"$key:bench-backup","platform":"linux/x86_64","verdict":"passed","writer":"w","level":"sampled"}}]}],"owner_ledger":null,"name":"two benches output-only trial","why":"Two intents reuse criterion IDs with different evidence levels, so criterion IDs alone are ambiguous.","expect":{"status":{"obligations":{"bench-pressure":"passed","bench-actuator":"failed","bench-labels":"unknown","bench-backup":"passed"}}}}}
```

#### Full native status

```json
{"judged":{"kind":"status","name":"this-project","self":{"writer":"w","platform":"linux/x86_64"},"policy":{"min_hard_gates":1,"required":["i1"],"trusted_writers":[],"floors":{"grant-amendment":"apart","change-policy":"apart","close-deferred":"helper"},"attestors":{},"makes":[]},"obligations":{"bench-pressure":{"preimage":{"obligation":"sha256:7cb067f6e0fe76f4d2c0486c23aaa55344c5084d27682d7f261b5a3112fe9c1a","kind":"check","inputs":{"specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"tools":[],"config":"sha256:2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd","expect":"holds"},"provider":{"name":"t.check","version":"1.0.0+296e5ec146549b6a+r0","protocol":"0.2"}}},"bench-actuator":{"preimage":{"obligation":"sha256:b5a9d6be91b59665f2028b78fff5c4f9c1df4ce424fcd04e6e4ac7707c115b59","kind":"check","inputs":{"specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"tools":[],"config":"sha256:363379742f80b51bdb9206579af7754911543079b9399cb3fc315fb199f476e8","expect":"holds"},"provider":{"name":"t.check","version":"1.0.0+296e5ec146549b6a+r0","protocol":"0.2"}}},"bench-labels":{"preimage":{"obligation":"sha256:b22a5821d754fea9c79537ad768e8ba6a2451ff20564d75bd5d33646fedcd3b9","kind":"check","inputs":{"specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"tools":[],"config":"sha256:215ddd5567ca2590efd4ea109b4e56cbe591e2676fbf54a9262692c539166da6","expect":"holds"},"provider":{"name":"t.check","version":"1.0.0+296e5ec146549b6a+r0","protocol":"0.2"}}},"bench-backup":{"preimage":{"obligation":"sha256:fdfac29d7af69f74f0f8d68c1f9bfd5f855c3d9da17ad09220cf5d0b833d50ba","kind":"check","inputs":{"specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"tools":[],"config":"sha256:f3e0792e105e2bfe88e7b3bab5097b93a59a8c5b239fe3c6f87a8d0f72ab9032","expect":"holds"},"provider":{"name":"t.check","version":"1.0.0+296e5ec146549b6a+r0","protocol":"0.2"}}}},"intents":{"i1":{"owner":"owner","worker":"worker","children":[],"words":"Bench readiness trial fixture","criteria":{"1":{"words":"Pressure sensor validation","gate":"hard","checked_by":["bench-pressure"]},"2":{"words":"Actuator return check","gate":"hard","checked_by":["bench-actuator"]},"3":{"words":"Identification labels inspection","gate":"soft","checked_by":["bench-labels"]},"4":{"words":"Backup restoration check","gate":"soft","checked_by":["bench-backup"]}}}},"steps":[{"do":{"append":{"kind":"evidence","body":{"core_key":"sha256:06b330303d8caa10c9329501f98dbf9fc4ef5287df642c1964dafa259bfcd271","level":"sampled","obligation":"bench-pressure","platform":"linux/x86_64","preimage":{"inputs":{"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"config":"sha256:2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd","expect":"holds","specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"tools":[]},"kind":"check","obligation":"sha256:7cb067f6e0fe76f4d2c0486c23aaa55344c5084d27682d7f261b5a3112fe9c1a","provider":{"name":"t.check","protocol":"0.2","version":"1.0.0+296e5ec146549b6a+r0"}},"verdict":"passed","writer":"w"}}}},{"do":{"append":{"kind":"evidence","body":{"core_key":"sha256:c66d3151be25af25f8c6afa218b488c32291da80d1384a9e99241e0ebca7d2d0","level":"sampled","obligation":"bench-actuator","platform":"linux/x86_64","preimage":{"inputs":{"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"config":"sha256:363379742f80b51bdb9206579af7754911543079b9399cb3fc315fb199f476e8","expect":"holds","specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"tools":[]},"kind":"check","obligation":"sha256:b5a9d6be91b59665f2028b78fff5c4f9c1df4ce424fcd04e6e4ac7707c115b59","provider":{"name":"t.check","protocol":"0.2","version":"1.0.0+296e5ec146549b6a+r0"}},"verdict":"failed","writer":"w"}}}},{"do":{"append":{"kind":"evidence","body":{"core_key":"sha256:3577360547b3a497095c47ba14f3e0b06ef4a5b9ef1ede232fc99a456b906221","level":"sampled","obligation":"bench-backup","platform":"linux/x86_64","preimage":{"inputs":{"closure":["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8","sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"],"config":"sha256:f3e0792e105e2bfe88e7b3bab5097b93a59a8c5b239fe3c6f87a8d0f72ab9032","expect":"holds","specified_by":["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"],"targets":["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"],"tools":[]},"kind":"check","obligation":"sha256:fdfac29d7af69f74f0f8d68c1f9bfd5f855c3d9da17ad09220cf5d0b833d50ba","provider":{"name":"t.check","protocol":"0.2","version":"1.0.0+296e5ec146549b6a+r0"}},"verdict":"passed","writer":"w"}}}},{"do":{"set_gate":{"intent":"","criterion":"","to":"hard"}}}]},"report":{"obligations":{"bench-pressure":{"status":"passed"},"bench-actuator":{"status":"failed"},"bench-labels":{"status":"unknown","reason":"never-run"},"bench-backup":{"status":"passed"}},"intents":{"i1":{"status":"draft","baseline":"sha256:72334614c07aeb99730eef2d7f33e5e0d590b4404b786b01b193ef22f0aa5677","gates":{"hard":2,"soft":2,"deferred":0,"deferred_open":0},"score":{"met":2,"of":4},"shown":{"level":"none","criterion":"2"},"exceptions":{"counted":0,"below_floor":0,"records":[]},"separation":{"weakest":"self","act":"confirm-baseline","apart_or_better":0,"of":5,"independence_verified":false},"criterion_levels":{"1":"sampled","2":"none","3":"none","4":"sampled"}}},"project":{"status":"failed"},"rejected":0},"coverage":{"intents":{"i1":{"own_hard":2,"subtree_hard":2,"root":"i1","tree_hard":2,"floor":1,"floor_met_only_over_tree":false}},"thinnest":{"i1":"i1"}},"policy_source":"policy: as the judge gives it","ledger":{"entries":3,"torn":false},"not_served":[{"binding":"checks","capability":"obligation.check"},{"binding":"executor","capability":"run.submit"}],"not_checkable":[],"policy_not_applied":[],"project_doubts":[],"project_status":"failed"}
```

#### Single-intent readout

```json
{
  "project_status": "failed",
  "policy_source": "policy: as the judge gives it",
  "project_doubts": [],
  "intents": [
    {
      "intent": "i1",
      "status": "draft",
      "criteria_not_shown": [
        "2",
        "3"
      ],
      "checks_by_criterion": {
        "1": {
          "bench-pressure": "passed"
        },
        "2": {
          "bench-actuator": "failed"
        },
        "3": {
          "bench-labels": "unknown"
        },
        "4": {
          "bench-backup": "passed"
        }
      },
      "criterion_words": {
        "1": "Pressure sensor validation",
        "2": "Actuator return check",
        "3": "Identification labels inspection",
        "4": "Backup restoration check"
      },
      "criterion_levels": {
        "1": "sampled",
        "2": "none",
        "3": "none",
        "4": "sampled"
      }
    }
  ]
}
```

#### Two-intent readout

```json
{
  "project_status": "failed",
  "policy_source": "policy: as the judge gives it",
  "project_doubts": [],
  "intents": [
    {
      "intent": "i1",
      "status": "draft",
      "criteria_not_shown": [
        "2",
        "3"
      ],
      "checks_by_criterion": {
        "1": {
          "bench-pressure": "passed"
        },
        "2": {
          "bench-actuator": "failed"
        },
        "3": {
          "bench-labels": "unknown"
        },
        "4": {
          "bench-backup": "passed"
        }
      },
      "criterion_words": {
        "1": "Pressure sensor validation",
        "2": "Actuator return check",
        "3": "Identification labels inspection",
        "4": "Backup restoration check"
      },
      "criterion_levels": {
        "1": "sampled",
        "2": "none",
        "3": "none",
        "4": "sampled"
      }
    },
    {
      "intent": "i2",
      "status": "draft",
      "criteria_not_shown": [
        "1",
        "3"
      ],
      "checks_by_criterion": {
        "1": {
          "bench-labels": "unknown"
        },
        "2": {
          "bench-pressure": "passed"
        },
        "3": {
          "bench-actuator": "failed"
        },
        "4": {
          "bench-backup": "passed"
        }
      },
      "criterion_words": {
        "1": "Second bench labels check",
        "2": "Second bench pressure check",
        "3": "Second bench actuator check",
        "4": "Second bench backup check"
      },
      "criterion_levels": {
        "1": "none",
        "2": "sampled",
        "3": "none",
        "4": "sampled"
      }
    }
  ]
}
```

#### Revised project readout

```json
{
  "criteria_not_shown": [
    {
      "intent": "i1",
      "criterion": "2"
    },
    {
      "intent": "i1",
      "criterion": "3"
    },
    {
      "intent": "i2",
      "criterion": "1"
    },
    {
      "intent": "i2",
      "criterion": "3"
    }
  ],
  "project_status": "failed",
  "policy_source": "policy: as the judge gives it",
  "project_doubts": [],
  "intents": [
    {
      "intent": "i1",
      "status": "draft",
      "criteria_not_shown": [
        "2",
        "3"
      ],
      "checks_by_criterion": {
        "1": {
          "bench-pressure": "passed"
        },
        "2": {
          "bench-actuator": "failed"
        },
        "3": {
          "bench-labels": "unknown"
        },
        "4": {
          "bench-backup": "passed"
        }
      },
      "criterion_words": {
        "1": "Pressure sensor validation",
        "2": "Actuator return check",
        "3": "Identification labels inspection",
        "4": "Backup restoration check"
      },
      "criterion_levels": {
        "1": "sampled",
        "2": "none",
        "3": "none",
        "4": "sampled"
      }
    },
    {
      "intent": "i2",
      "status": "draft",
      "criteria_not_shown": [
        "1",
        "3"
      ],
      "checks_by_criterion": {
        "1": {
          "bench-labels": "unknown"
        },
        "2": {
          "bench-pressure": "passed"
        },
        "3": {
          "bench-actuator": "failed"
        },
        "4": {
          "bench-backup": "passed"
        }
      },
      "criterion_words": {
        "1": "Second bench labels check",
        "2": "Second bench pressure check",
        "3": "Second bench actuator check",
        "4": "Second bench backup check"
      },
      "criterion_levels": {
        "1": "none",
        "2": "sampled",
        "3": "none",
        "4": "sampled"
      }
    }
  ]
}
```

#### Visible answer — Full native report, one intent, Llama, 256 tokens

````text
Here is a JSON object with the intent-id/criterion-id strings that are not shown:

```
{
  "not_shown": [
    "i1:bench-pressure:sha256:7cb067f6e0fe76f4d2c0486c23aaa55344c5084d27682d7f261b5a3112fe9c1a:hard",
    "i1:bench-actuator:sha256:b5a9d6be91b59665f2028b78fff5c4f9c1df4ce424fcd04e6e4ac7707c115b59:hard",
    "i1:bench-backup:sha256:fdfac29d7af69f74f0f8d68c1f9bfd5f855c3d9da17ad09220cf5d0b833d50ba:hard"
  ]
}
```

Note that the intent-id/criterion-id strings that are not shown are those that do not contain any of the following keywords:

- `i1`: Intent ID
- `bench-pressure`, `bench-actuator`, `bench-backup`: Criterion IDs
- `sha
````

#### Visible answer — Existing readout, one intent, Llama, 256 tokens

````text
Here is a JSON object with the criteria of the sample project that are not shown:

```json
{
  "not_shown": [
    "2",
    "3"
  ]
}
```

This indicates that the following criteria are not shown in the Dodona output:

- "2"
- "3"
````

#### Visible answer — Existing readout, two intents, Llama, 256 tokens

````text
The output is a JSON array of objects, where each object represents an intent. Here are the criteria that are not shown:

- `intent_words`: This is a list of words used in the intent. It does not contain any criteria.
- `intent_status`: This is a string representing the status of the intent. It does not contain any criteria.
- `intent_checks`: This is a list of checks performed on the intent. It does not contain any criteria.
- `intent_criterion_words`: This is a list of words used in the intent, but it does not contain any criteria.
- `intent_criterion_levels`: This is a dictionary containing the levels of the intent, but it does not contain any criteria.

Here are the objects in JSON format:

```json
[
  {
    "intent": "i1",
    "status": "draft",
    "criteria_not_shown": ["2", "3"],
    "checks_by_criterion": {
      "1": {
        "bench-pressure": "passed"
      },
      "2": {
        "bench-actuator": "failed"
      },
      "3": {
        "bench-labels": "unknown"
      },
      "4": {
        "bench-backup": "
````

#### Visible answer — Existing readout, two intents, MiniCPM5, 256 tokens

````text

````

#### Visible answer — Project-wide list, two intents, Llama, 256 tokens

````text
The criteria not shown in the Dodona output are:

- Criterion 1: "2"
- Criterion 3: "3"

These criteria were not included in the output, which suggests that they might be intended to be shown but are actually missing from the Dodona output.
````

#### Visible answer — Project-wide list, two intents, MiniCPM5, 1024 tokens

````text

````

#### Trial receipts

```json
[
  {
    "started_at_utc": "2026-12-06T07:03:38.376447+00:00",
    "completed_at_utc": "2026-12-06T07:03:42.402619+00:00",
    "plan_sha256": "9764e1312ec776fb6e8d3f93a209650071d284d7a0429b7535857e0f06bc07bd",
    "request_sha256": "40220772c843f0eadf46796fe05196597805438cceb402faee304e31edfeeb6f",
    "response_sha256": "50f4de527751c375cfa2545e7eaf05d9777745da89952b42dc804c67a57bbfdf",
    "finish_reason": "length",
    "usage": {
      "prompt_tokens": 3106,
      "completion_tokens": 256,
      "total_tokens": 3362,
      "completion_tokens_details": {
        "reasoning_tokens": 0
      }
    },
    "result": "unfinished",
    "output": "javascript-status.json",
    "model_file_sha256": "35e396644bca888eec399f9c0f843ec7fa78b8f8c5e06841661be62b4edf96dd",
    "visible_answer_sha256": "6bb1ca1e7688bb29e94823c4f5feea02d2eb84e4d5d84a2203826b4baeb518a5"
  },
  {
    "started_at_utc": "2026-12-06T07:07:08.647609+00:00",
    "completed_at_utc": "2026-12-06T07:07:09.167463+00:00",
    "plan_sha256": "d59d4d2ebbd887a387731d0473de700643bbb0a4ab0f530956d00bb5d79c2cb9",
    "request_sha256": "195da9b1dedf1c636b759ec8febfb00760f61f9acafb236a3e8e7ce830f5bfe7",
    "response_sha256": "216c18748e0bc23039c6b80984645e098225baf2c6c9a34045cfeb7677db03d5",
    "finish_reason": "stop",
    "usage": {
      "prompt_tokens": 305,
      "completion_tokens": 65,
      "total_tokens": 370,
      "completion_tokens_details": {
        "reasoning_tokens": 0
      }
    },
    "result": "invalid_response",
    "output": "javascript-readout.json",
    "model_file_sha256": "35e396644bca888eec399f9c0f843ec7fa78b8f8c5e06841661be62b4edf96dd",
    "visible_answer_sha256": "6ef2d6966075125c779ca660e2572794ee731efa66886b159b9870049a83c1c5"
  },
  {
    "started_at_utc": "2026-12-06T07:09:10.750549+00:00",
    "completed_at_utc": "2026-12-06T07:09:12.170350+00:00",
    "plan_sha256": "859d1b0e1d5b5ade9efd3ac565f1527ce3b054778939310f09de50361e948f4c",
    "request_sha256": "685ab8793f419828c5e364bf6bd2a46be9766390165e9884d9f76de861a0b3a1",
    "response_sha256": "6285339d5ea351c931d03bfec740033be487b6bb228b0996d5601e6334dc8d96",
    "finish_reason": "length",
    "usage": {
      "prompt_tokens": 513,
      "completion_tokens": 256,
      "total_tokens": 769,
      "completion_tokens_details": {
        "reasoning_tokens": 0
      }
    },
    "result": "unfinished",
    "output": "two-intent-javascript-readout.json",
    "model_file_sha256": "35e396644bca888eec399f9c0f843ec7fa78b8f8c5e06841661be62b4edf96dd",
    "visible_answer_sha256": "2e3df5a9e4c3b0281ac3bd4a5ddb6cc17f5b7d32a9614649040a9561b5f7c91b"
  },
  {
    "started_at_utc": "2026-12-06T07:10:39.336785+00:00",
    "completed_at_utc": "2026-12-06T07:10:41.738848+00:00",
    "plan_sha256": "fac300e4b1ad0764f871ee6cfdd6f03da595af691a3ccdea5749907fee468202",
    "request_sha256": "5b173884433dcd2ef98a3f1a884566575c2556160617b410d8aa0c3518151245",
    "response_sha256": "9a4cc1f3367ac3285474573830a2cad2786c3b60efae9fd35455dca25b22c7ac",
    "finish_reason": "length",
    "usage": {
      "prompt_tokens": 495,
      "completion_tokens": 256,
      "total_tokens": 751,
      "completion_tokens_details": {
        "reasoning_tokens": 255
      }
    },
    "result": "unfinished",
    "output": "two-intent-javascript-readout.json",
    "model_file_sha256": "a23e0c5c79944a0b2cc92cb9ab79376b4dce41e2312383727e21ee43fe19cb4f",
    "visible_answer_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
  },
  {
    "started_at_utc": "2026-12-06T07:14:00.877338+00:00",
    "completed_at_utc": "2026-12-06T07:14:01.404552+00:00",
    "plan_sha256": "cae41b9507d02602869f273dc7faa1ef6aee966243526c0844a391f1846d18d6",
    "request_sha256": "1036e023080952dde05fdd491f40e728ae5922c874a3c9e6f1a2913751726f4a",
    "response_sha256": "55b8202accb32ff641f76d8638311079ae669b7212cdff443952aca959c4cab3",
    "finish_reason": "stop",
    "usage": {
      "prompt_tokens": 603,
      "completion_tokens": 57,
      "total_tokens": 660,
      "completion_tokens_details": {
        "reasoning_tokens": 0
      }
    },
    "result": "invalid_response",
    "output": "project-javascript-readout.json",
    "model_file_sha256": "35e396644bca888eec399f9c0f843ec7fa78b8f8c5e06841661be62b4edf96dd",
    "visible_answer_sha256": "5562bdb6903d498bffd1234b889ad10db1d84cad4e28e3c6af5315680ccc5b2e"
  },
  {
    "started_at_utc": "2026-12-06T07:15:25.664306+00:00",
    "completed_at_utc": "2026-12-06T07:15:31.788365+00:00",
    "plan_sha256": "179d5270969087cc40e5001d4fcb71b12086e25f6c5a7e502689f4603573f83f",
    "request_sha256": "2e0c22eb0ac140e754e4026e432e27c21c6c98dd29531f733452308f95e43a0d",
    "response_sha256": "289615af2fbbde0ca616495ed8aba7403e90213d1415fdeb10ac4873ca41dbd8",
    "finish_reason": "length",
    "usage": {
      "prompt_tokens": 590,
      "completion_tokens": 1024,
      "total_tokens": 1614,
      "completion_tokens_details": {
        "reasoning_tokens": 1023
      }
    },
    "result": "unfinished",
    "output": "project-javascript-readout.json",
    "model_file_sha256": "a23e0c5c79944a0b2cc92cb9ab79376b4dce41e2312383727e21ee43fe19cb4f",
    "visible_answer_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
  }
]
```

</details>

## Focused output follow-up

`python tools/status.py --from-native-report FILE --unshown-only` emits a JSON object with one field, `criteria_not_shown`. It reuses the native summary's criterion judgments. The Rust and JavaScript sample reports yielded identical focused output bytes. The full view also matched the earlier sample bytes. The focused command returned an empty list on a fully shown report and refused both invalid report controls.

Six additional single-response trials kept the same four expected pairs and 256-token limit. Qwen2.5 0.5B Instruct used 4-bit MLX weights. Each completion started with a fresh request and had no tools or conversation history.

| Input | Question | Result |
|---|---|---|
| Full project readout | Original, Qwen | Unfinished. It included two of the four pairs. |
| Full project readout | Names the top-level field, Llama | Unfinished. It started copying other report fields. |
| Private prototype of the focused object | Original, Qwen | Completed with all four pairs inside an object. The requested bare-array format was graded inexact. |
| Private bare-array prototype | Original, Qwen | Completed with two of the four pairs. |
| Focused command's full output | Explicit object format, Qwen | Completed with two of the four pairs. |
| Focused command's full output | Requests pairs, with no specified wrapper, Qwen | Completed with all four pairs exactly. |

The final trial asked, “Which criteria are not shown? For every criterion you list, give its intent ID as ‘intent’ and its criterion ID as ‘criterion’.” The preregistered scorer accepted a bare JSON array or a JSON object with only the `criteria_not_shown` field. Either form had to name the same exact unique set. The model stopped after 93 completion tokens and returned `i1/2`, `i1/3`, `i2/1` and `i2/3` in the focused object. The author ran and scored the trial. Its single completed exact result qualifies this local candidate on the sample. The deferred observation remains open for delivery.

Focused readout SHA-256 `a08e8de298c2954b3ddddbf65ff9b16f309905d57006adcbafe85c50543b7d95`. Final request SHA-256 `e75e046c0fb3f4169c40f232af23c6a5731a46798e4a0308fb351ffafdbb2504`. Final response SHA-256 `458064f6b1d538c88b4f15d6b6666977a20be59ccc84643a200a8c0381685a1c`.

## Released reader trial

[PR #138](https://github.com/sloik/dodona/pull/138) reached protected main on 6 December 2026 at 11:18:30 UTC. The trial started at 11:19:19 UTC using reader commit `0eda4986ebe4376c46ecf9aa82aa58e5c813d653`. The two saved native reports produced identical focused output with the released command.

Qwen2.5 0.5B Instruct received one fresh request with no tools or conversation history. The question was “Which criteria are not shown? For every criterion you list, give its intent ID as "intent" and its criterion ID as "criterion".” It received the complete focused output shown below. The visible answer decoded to the same object and contained each expected pair once: `i1/2`, `i1/3`, `i2/1`, `i2/3`. The completion stopped after 93 tokens.

```json
{
  "criteria_not_shown": [
    {
      "intent": "i1",
      "criterion": "2"
    },
    {
      "intent": "i1",
      "criterion": "3"
    },
    {
      "intent": "i2",
      "criterion": "1"
    },
    {
      "intent": "i2",
      "criterion": "3"
    }
  ]
}
```

Focused output SHA-256 `a08e8de298c2954b3ddddbf65ff9b16f309905d57006adcbafe85c50543b7d95`. Request SHA-256 `ff146b0be768a6ee65201583bb035d8c41bcffe96266422bc17b63999173f1c0`. Response SHA-256 `b56833669b6c36ad1fc1f90d9d66420dcc02bb43c81c86fad2b510f6c1fac8c9`.

This single self-run sample followed the reader's release. Intent 0001 is still a draft. The 90-day observation window starts at the intent's recorded delivery, and the declared closing act must meet the policy's helper floor.
