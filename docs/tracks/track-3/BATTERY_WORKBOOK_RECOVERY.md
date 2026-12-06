# Nine NMC811 scenario workbooks: extraction and rights review

Retrieved with the existing supplied archive `EV/SuplementaryInfomation_Vinit2025_lca.zip`; publisher record: [Patil et al. Zenodo supplement](https://zenodo.org/records/19690476), CC BY 4.0. The archive is not committed. The nine XLSX files are valid ZIP files, with eight visible sheets each and no hidden sheets, formulas, defined names, external links, pivot caches, charts, data connections or macros. Their worksheet XML falsely declares `<dimension ref="A1"/>` despite thousands of populated cells. `openpyxl` read-only mode with `reset_dimensions()` recovers the data; direct XML inspection independently confirmed populated `<c>` and `<v>` elements. Formula evaluation and Excel automation were unnecessary.

| File (in supplied archive) | Product/scenario | Recovery locator | Numerical result found | Load outcome |
| --- | --- | --- | --- | --- |
| `LCA-typA-Combined Electricity.xlsx` | 1 kg NMC811 cell; combined electricity | `Calculation setup`; `Impacts!E4` | CML v4.8 2016 climate result | Held |
| `LCA-Type A -Actual electricity mix tamilnadu.xlsx` | 1 kg NMC811 cell; Tamil Nadu mix | Same | CML v4.8 2016 climate result | Held |
| `LCA-Type A-Coal(Indian Average).xlsx` | 1 kg battery; Indian-average coal scenario | Same | CML v4.8 2016 **no LT** climate result | Held |
| `LCA-Type B -Hard Coal.xlsx` | 1 kg NMC811 prismatic battery; hard coal | Same | CML v4.8 2016 **no LT** climate result | Held |
| `LCA-type B Combined-Electricity.xlsx` | 1 kg NMC811 prismatic battery; combined electricity | Same | CML v4.8 2016 **no LT** climate result | Held |
| `LCA-typeA-Hard Coal Electricity.xlsx` | 1 kg NMC811 prismatic battery; hard coal | Same | CML v4.8 2016 **no LT** climate result | Held |
| `LCA-typeA-Hydro Power.xlsx` | 1 kg NMC811 prismatic battery; hydro | Same | CML v4.8 2016 **no LT** climate result | Held |
| `LCA-typeA-Nuclear Energy.xlsx` | 1 kg NMC811 prismatic battery; nuclear | Same | CML v4.8 2016 **no LT** climate result | Held |
| `LCA_typeA-Wind_1_3MW Electricity.xlsx` | 1 kg NMC811 prismatic battery; wind | Same | CML v4.8 2016 **no LT** climate result | Held |

The OpenLCA `Inventory` sheets contain thousands of cumulative exchanges, including named ecoinvent APOS providers. The first two `Impacts!E4` results are identical; hydro and wind also have identical climate totals. The source setup does not by itself explain these equalities. `no LT` excludes long-term emissions and must not be silently combined with the standard climate category. The workbooks model NMC811, not LFP, and do not establish Indian factory measurements or a Nexon pack.

The [ecoinvent EULA](https://ecoinvent.org/app/uploads/2024/07/EULA_new_branding_08_11_2023.pdf) permits certain occasional static aggregated disclosures but restricts database-like redistribution and dynamic software disclosure of calculated data (sections 6–7). Zenodo's CC BY label alone does not resolve the upstream ecoinvent rights for this application. The recovered numerical outputs and exact SHA-256 digests are preserved only in `/tmp/mobius-battery-workbook-recovery-private.json` for internal curator review, outside Git. No workbook output is in the public dataset or API. An appropriate permission decision is required before adding any calculated score to a distributable database.
