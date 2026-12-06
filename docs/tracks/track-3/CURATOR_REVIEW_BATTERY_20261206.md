# Battery draft curator review packet

## Final added battery records

| Record | Value | Locator | Human review needed |
| --- | ---: | --- | --- |
| `battery-pack-lfp-hao-china-2017` | 109.3 kg CO2e/kWh | [Hao et al.](https://doi.org/10.3390/su9040504), PDF p. 9 Table 6 | Confirm full battery boundary, GWP method, historical Chinese model and no Nexon applicability. |
| `battery-pack-mass-lfp-hao-2017` | 230 kg | Same PDF p. 4 Table 1 | Confirm complete 28 kWh battery mass, not cell mass. |
| `battery-pack-specific-energy-lfp-hao-2017` | 122 Wh/kg | Same PDF p. 4 Table 1 | Confirm rounded battery-level value. |
| `battery-manufacturing-lfp-verma-india-2026` | 56.2 kg CO2e/kWh | [Verma et al.](https://doi.org/10.3390/min16030247), PDF p. 11 Table 6; pp. 5–6 Table 1 | Confirm mining exclusion, treatment of imported battery-grade material, GWP version and double-counting boundaries. |
| `battery-manufacturing-nmc532-verma-india-2026` | 72.22 kg CO2e/kWh | Same PDF and tables | Confirm same boundary; retain chemistry mismatch with Nexon LFP. |

All five records are draft and unverified. The Hao PDF SHA-256 is `4edeb95385a9dfb33402f59d73fe4ee835b09607684cc901ec115f041a2eefe4`; the Verma PDF SHA-256 is `ab783cbd202b8c3def71539643ce51950389f905193fda18719708df2447a493`. Both articles state CC BY 4.0. Do not promote the factors until the methods and applicability checks above are signed by a human curator.

All seven new records were extracted by an AI agent and remain **unverified** and **draft**. The PDFs are not committed. Source links, local SHA-256 digests and locators permit independent review.

| Record | Value and unit | Source and locator | Interpretation to verify |
| --- | --- | --- | --- |
| `battery-pack-nmc111-dai-2019` | 72.9 kg CO2e per gross kWh | Dai et al. (2019), [Batteries 5(2), 48](https://doi.org/10.3390/batteries5020048), PDF p. 5 Fig. 2 and p. 3; SHA `db4575e609540bd05b2c6c258291cc4bda8f752a6a69c405933a8a288a8ecee8` | Cradle-to-gate **pack**, 23.5 kWh gross, 165 kg, NMC111; AR5 GWP100. Materials and cell energy included; assembly energy assumed zero. Generic mixed supply chain, not LFP or Nexon. CC BY 4.0 on PDF p. 15. |
| `battery-pack-specific-energy-nmc111-dai-2019` | 143 Wh/kg | Same paper, PDF p. 3, first paragraph | Gross pack specific energy; separately states 197 Wh/kg at cell level. The 143 Wh/kg is rounded from 23.5 kWh/165 kg. Generic NMC111 only. |
| `battery-cell-manufacturing-electricity-nmc811-model` | 20.11 kWh electricity per kWh cell capacity | Patil et al. (2026), [Zenodo supplement](https://zenodo.org/records/19690476), PDF p. 2 process table; SHA `56b450e1235de4efdceca3110bbe5bac3bce058367871fc28e2d09fab72e6c53` | Sum of 13 process entries. Gate-to-gate modeled energy for an NMC811 cell study in India, drawn from Llamas-Orozco et al. (2023); no production emission factor or Indian factory measurement. Zenodo lists CC BY 4.0. |
| `battery-cell-manufacturing-gas-nmc811-model` | 21.38 kWh natural gas energy per kWh cell capacity | Same supplement, PDF p. 2 natural gas column | Sum of 13 process entries. Keep separate from electricity, and specify thermal/fuel energy before pairing with a gas emission factor. |

Confirm the two process-energy column sums against the rendered table, source year, applicability of Llamas-Orozco inventory, and whether the natural-gas unit is lower or higher heating value. Do not combine the complete NMC111 pack factor with its material or production-energy constituents. Neither battery source establishes a Nexon.ev LFP pack inventory.

## Company-average assembly proxy inputs

| Record | Value and unit | Source and locator | Interpretation to verify |
| --- | --- | --- | --- |
| `tata-pv-fy26-electricity-per-vehicle` | 361.111111 kWh/vehicle | [TMPVL FY2025–26 report](https://nsearchives.nseindia.com/annual_reports/AR_29395_TMPV_2025_2026_A_21445169_15062026215933.pdf), PDF p. 77, 1.30 GJ/vehicle; SHA `88bf67991efaa3f1e5330c67fffde7c2232465f5c7af1478098babbea2af9778` | Conversion 1.30 GJ × 277.777778 kWh/GJ. Company-average operations, not Nexon plant. FY26 electricity mix reported 78% renewable on p. 77, so national grid factor cannot be applied uncritically. |
| `tata-pv-fy26-fuel-energy-per-vehicle` | 740 MJ/vehicle | Same report, PDF p. 77, 0.74 GJ/vehicle | Conversion 0.74 GJ × 1,000 MJ/GJ. Multi-fuel company average, not plant thermal consumption. Fuel mix needed before emissions conversion. |

Both records are unverified draft inputs. The p. 77 direct and indirect totals sum to 1,306,538 GJ, consistent with 2.04 GJ/vehicle for 640,286 vehicles, but the p. 571 electricity-source breakout does not reconcile with p. 77. Reconcile the reporting boundaries before using either as a modeled assembly input. The annual report provides isolated facts but no explicit dataset redistribution licence; retain attribution and do not redistribute its PDF.

## Road freight draft

`road-freight-diesel-12-16t-giz-2022` is **0.05 kg CO2 per payload tonne-km**, reported in GIZ India/TERI (2022), *Freight Greenhouse Gas Calculator User Instruction Guide*, PDF p. 26 (printed p. 10), Table 4. The source PDF SHA-256 is `1ce1b46d8080eba234fd697d3b40b4a9bc9dc3e6d2e4091bd0db3781a33f13fa`. Table 3 gives 2.6444 kg CO2/L diesel; Table 4 gives 10 t payload and 5.10 km/L. Their unrounded product is 0.05185 kg CO2/tkm, consistent with the reported 0.05. The factor is combustion-only CO2 despite the guide's broader WTW description. Curator review must confirm payload applicability, rounding, empty-trip allocation and numerical reuse permission. It cannot fill the WTW CO2e placeholder.
