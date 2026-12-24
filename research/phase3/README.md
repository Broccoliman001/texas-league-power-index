# Phase 3 — historical predictive validation

Current production formula unchanged.

Primary endpoint: out-of-sample log loss (lower is better). All candidates are research-only.
Calibration fits use earlier seasons or the 2026 first half; games from the prediction date are withheld.

## 2026_first_to_second_half
Training games: 341; test games: 345.

| Candidate | Log loss | Brier | Accuracy | Block log loss |
|---|---:|---:|---:|---:|
| overall_win_pct | 0.68592 | 0.24642 | 56.52% | 1.04175 |
| overall_no_owp | 0.68873 | 0.24780 | 55.07% | 1.05089 |
| overall_owp_ablation_0 | 0.68882 | 0.24785 | 55.07% | 1.05124 |
| overall_balanced | 0.68939 | 0.24813 | 55.07% | 1.05441 |
| overall_owp_ablation_10 | 0.68944 | 0.24816 | 55.65% | 1.05384 |
| overall_prior_0 | 0.68974 | 0.24831 | 55.36% | 1.05507 |
| overall_owp_ablation_15 | 0.68992 | 0.24839 | 55.36% | 1.05593 |
| overall_smooth_90 | 0.69004 | 0.24846 | 55.36% | 1.05714 |
| overall_rd_heavy | 0.69016 | 0.24851 | 54.78% | 1.05653 |
| overall_reduced_owp | 0.69018 | 0.24852 | 55.07% | 1.05694 |
| overall_owp_0.4_0.6 | 0.69030 | 0.24857 | 55.36% | 1.05761 |
| recent_window_30_30 | 0.69062 | 0.24868 | 53.91% | 1.04750 |
| overall_smooth_75 | 0.69069 | 0.24878 | 55.36% | 1.05854 |
| overall_run_diff | 0.69079 | 0.24882 | 53.04% | 1.05866 |
| overall_pythag | 0.69094 | 0.24890 | 52.46% | 1.05950 |
| overall_smooth_50 | 0.69117 | 0.24901 | 55.36% | 1.06021 |
| overall_smooth_25 | 0.69132 | 0.24908 | 55.36% | 1.06128 |
| overall_current | 0.69139 | 0.24911 | 55.07% | 1.06268 |
| recent_window_24_42 | 0.69168 | 0.24917 | 53.04% | 1.07045 |
| overall_owp_0.475_0.525 | 0.69289 | 0.24984 | 54.20% | 1.07002 |
| overall_prior_30 | 0.69316 | 0.24995 | 55.07% | 1.07100 |
| blend_half_0 | 0.69326 | 0.24995 | 55.07% | 1.06327 |
| home_only | 0.69326 | 0.25006 | 48.12% | 1.07535 |
| blend_half_35 | 0.69327 | 0.24998 | 54.78% | 1.05791 |
| overall_z_components | 0.69347 | 0.25015 | 53.33% | 1.07469 |
| recent_win_pct | 0.69422 | 0.25042 | 53.33% | 1.06508 |
| blend_half_70 | 0.69480 | 0.25072 | 53.04% | 1.06224 |
| active_half_current | 0.69679 | 0.25166 | 53.62% | 1.07103 |
| live_matchup_extended | 0.69690 | 0.25171 | 51.01% | 1.06684 |
| recent_no_owp | 0.69897 | 0.25269 | 55.36% | 1.06974 |
| recent_owp_ablation_0 | 0.69909 | 0.25274 | 55.65% | 1.07003 |
| recent_owp_ablation_10 | 0.70078 | 0.25352 | 54.78% | 1.08203 |
| recent_run_diff | 0.70122 | 0.25376 | 52.75% | 1.07776 |
| recent_rd_heavy | 0.70153 | 0.25387 | 54.78% | 1.08433 |
| recent_balanced | 0.70163 | 0.25391 | 51.88% | 1.09622 |
| recent_owp_ablation_15 | 0.70173 | 0.25396 | 53.04% | 1.08983 |
| recent_reduced_owp | 0.70199 | 0.25408 | 53.04% | 1.09058 |
| recent_current | 0.70354 | 0.25481 | 51.88% | 1.10832 |
| recent_z_components | 0.70400 | 0.25496 | 52.75% | 1.11552 |
| recent_owp_0.475_0.525 | 0.70435 | 0.25521 | 53.04% | 1.11237 |
| recent_owp_0.4_0.6 | 0.70468 | 0.25532 | 52.17% | 1.10803 |
| recent_window_24_24 | 0.70493 | 0.25542 | 52.46% | 1.12193 |
| recent_window_12_24 | 0.72211 | 0.26334 | 50.43% | 1.22162 |
| recent_window_6_18 | 0.72910 | 0.26653 | 51.01% | 1.34099 |

## 2024_to_2025
Training games: 686; test games: 688.

| Candidate | Log loss | Brier | Accuracy | Block log loss |
|---|---:|---:|---:|---:|
| recent_win_pct | 0.68703 | 0.24697 | 51.60% | 0.99973 |
| recent_no_owp | 0.68788 | 0.24739 | 51.31% | 1.00338 |
| recent_owp_ablation_0 | 0.68792 | 0.24741 | 51.60% | 1.00359 |
| overall_win_pct | 0.68805 | 0.24749 | 51.60% | 1.01667 |
| overall_z_components | 0.68806 | 0.24747 | 53.63% | 1.01224 |
| overall_balanced | 0.68825 | 0.24758 | 54.36% | 1.01592 |
| overall_no_owp | 0.68832 | 0.24761 | 53.05% | 1.01386 |
| overall_owp_ablation_0 | 0.68835 | 0.24762 | 53.20% | 1.01386 |
| overall_prior_30 | 0.68844 | 0.24767 | 53.20% | 1.01488 |
| overall_owp_ablation_10 | 0.68846 | 0.24768 | 54.22% | 1.01484 |
| overall_owp_0.4_0.6 | 0.68846 | 0.24768 | 54.51% | 1.01625 |
| overall_owp_0.475_0.525 | 0.68850 | 0.24769 | 53.49% | 1.01346 |
| overall_owp_ablation_15 | 0.68851 | 0.24770 | 54.80% | 1.01533 |
| overall_pythag | 0.68853 | 0.24770 | 54.36% | 1.01253 |
| overall_reduced_owp | 0.68858 | 0.24774 | 54.36% | 1.01531 |
| overall_current | 0.68858 | 0.24774 | 53.78% | 1.01618 |
| overall_rd_heavy | 0.68866 | 0.24777 | 54.36% | 1.01482 |
| overall_smooth_25 | 0.68868 | 0.24779 | 53.34% | 1.01638 |
| overall_smooth_50 | 0.68878 | 0.24784 | 53.78% | 1.01687 |
| recent_owp_ablation_10 | 0.68893 | 0.24790 | 52.33% | 1.00804 |
| overall_run_diff | 0.68895 | 0.24791 | 53.63% | 1.01403 |
| recent_run_diff | 0.68895 | 0.24791 | 52.18% | 1.00822 |
| overall_prior_0 | 0.68895 | 0.24791 | 54.36% | 1.01865 |
| blend_half_35 | 0.68899 | 0.24794 | 52.76% | 1.01134 |
| overall_smooth_75 | 0.68902 | 0.24796 | 53.92% | 1.01745 |
| blend_half_70 | 0.68906 | 0.24797 | 53.49% | 1.01054 |
| blend_half_0 | 0.68914 | 0.24801 | 51.60% | 1.01264 |
| recent_rd_heavy | 0.68920 | 0.24804 | 52.03% | 1.00923 |
| active_half_current | 0.68925 | 0.24807 | 53.05% | 1.01036 |
| recent_owp_ablation_15 | 0.68951 | 0.24819 | 51.89% | 1.01051 |
| recent_reduced_owp | 0.68960 | 0.24823 | 51.74% | 1.01087 |
| overall_smooth_90 | 0.68973 | 0.24831 | 53.78% | 1.02064 |
| recent_balanced | 0.68989 | 0.24838 | 52.33% | 1.01196 |
| recent_owp_0.4_0.6 | 0.68997 | 0.24842 | 51.89% | 1.01332 |
| recent_z_components | 0.69009 | 0.24848 | 52.47% | 1.01333 |
| recent_window_24_42 | 0.69056 | 0.24872 | 48.69% | 1.01861 |
| recent_window_30_30 | 0.69076 | 0.24881 | 51.45% | 1.02045 |
| recent_current | 0.69086 | 0.24886 | 52.03% | 1.01570 |
| recent_window_24_24 | 0.69106 | 0.24896 | 52.18% | 1.01385 |
| recent_window_12_24 | 0.69111 | 0.24898 | 53.05% | 1.01470 |
| recent_owp_0.475_0.525 | 0.69126 | 0.24906 | 53.05% | 1.01719 |
| recent_window_6_18 | 0.69141 | 0.24913 | 52.62% | 1.02012 |
| home_only | 0.69213 | 0.24949 | 52.33% | 1.01988 |
| live_matchup_extended | 0.69703 | 0.25179 | 53.71% | 1.04722 |

## prior_seasons_to_2026
Training games: 1374; test games: 686.

| Candidate | Log loss | Brier | Accuracy | Block log loss |
|---|---:|---:|---:|---:|
| overall_prior_0 | 0.68710 | 0.24699 | 55.54% | 1.02661 |
| recent_no_owp | 0.68745 | 0.24717 | 54.08% | 1.02386 |
| recent_owp_ablation_0 | 0.68746 | 0.24717 | 54.08% | 1.02389 |
| overall_win_pct | 0.68751 | 0.24721 | 52.19% | 1.02938 |
| overall_balanced | 0.68756 | 0.24722 | 53.64% | 1.02595 |
| blend_half_0 | 0.68769 | 0.24728 | 53.35% | 1.02420 |
| overall_current | 0.68774 | 0.24731 | 54.81% | 1.02548 |
| recent_win_pct | 0.68776 | 0.24732 | 53.64% | 1.02740 |
| overall_prior_30 | 0.68782 | 0.24735 | 54.96% | 1.02548 |
| recent_run_diff | 0.68784 | 0.24736 | 54.81% | 1.02583 |
| overall_owp_0.4_0.6 | 0.68786 | 0.24737 | 54.37% | 1.02670 |
| overall_owp_0.475_0.525 | 0.68787 | 0.24737 | 55.39% | 1.02578 |
| blend_half_35 | 0.68787 | 0.24738 | 53.50% | 1.02400 |
| overall_smooth_25 | 0.68794 | 0.24741 | 54.52% | 1.02548 |
| overall_owp_ablation_15 | 0.68801 | 0.24745 | 54.08% | 1.02803 |
| recent_owp_ablation_10 | 0.68803 | 0.24745 | 54.81% | 1.02611 |
| overall_reduced_owp | 0.68809 | 0.24748 | 54.52% | 1.02825 |
| recent_rd_heavy | 0.68813 | 0.24750 | 54.37% | 1.02661 |
| overall_owp_ablation_10 | 0.68814 | 0.24751 | 53.50% | 1.02916 |
| overall_z_components | 0.68816 | 0.24751 | 54.37% | 1.02803 |
| overall_smooth_50 | 0.68816 | 0.24752 | 54.52% | 1.02611 |
| recent_window_24_42 | 0.68826 | 0.24756 | 53.79% | 1.02924 |
| overall_no_owp | 0.68833 | 0.24760 | 52.77% | 1.03103 |
| overall_owp_ablation_0 | 0.68836 | 0.24762 | 52.92% | 1.03111 |
| overall_rd_heavy | 0.68836 | 0.24762 | 53.79% | 1.02976 |
| overall_smooth_75 | 0.68846 | 0.24766 | 54.52% | 1.02768 |
| recent_owp_ablation_15 | 0.68848 | 0.24767 | 53.94% | 1.02807 |
| blend_half_70 | 0.68851 | 0.24770 | 53.06% | 1.02621 |
| recent_reduced_owp | 0.68851 | 0.24769 | 54.08% | 1.02823 |
| recent_z_components | 0.68855 | 0.24771 | 53.64% | 1.03019 |
| recent_owp_0.4_0.6 | 0.68880 | 0.24783 | 53.79% | 1.03005 |
| recent_balanced | 0.68898 | 0.24792 | 53.64% | 1.03038 |
| recent_window_30_30 | 0.68902 | 0.24794 | 53.50% | 1.02891 |
| overall_run_diff | 0.68903 | 0.24795 | 53.50% | 1.03298 |
| overall_smooth_90 | 0.68913 | 0.24799 | 53.64% | 1.03182 |
| overall_pythag | 0.68925 | 0.24806 | 53.79% | 1.03396 |
| active_half_current | 0.68926 | 0.24808 | 53.50% | 1.02946 |
| recent_current | 0.68986 | 0.24836 | 53.21% | 1.03449 |
| recent_window_24_24 | 0.68992 | 0.24839 | 52.48% | 1.03592 |
| recent_owp_0.475_0.525 | 0.69045 | 0.24866 | 52.33% | 1.03690 |
| recent_window_6_18 | 0.69079 | 0.24882 | 51.46% | 1.04705 |
| recent_window_12_24 | 0.69087 | 0.24886 | 53.50% | 1.04143 |
| live_matchup_extended | 0.69213 | 0.24939 | 52.19% | 1.04399 |
| home_only | 0.69326 | 0.25006 | 50.87% | 1.05088 |

Selected using 2025 test only: **recent_win_pct**.
See results.json for paired week-bootstrap intervals, candidate definitions, calibration bins, provenance and missing seasons.
Follow-up OWP ablations hold the 2:1 run differential-to-win% ratio fixed. They and paired contrasts are exploratory and not multiplicity-adjusted.
These historical tests do not establish that a formula change will improve future seasons; validate prospectively in 2027.
Weekly matchup blocks approximate series, not official series records. The live matchup extension is evaluated in the first half for research only.
