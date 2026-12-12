# Sensitivity to the planner interface

This secondary analysis follows the first Qwen study. The primary results
are already known. A total of 65 of 116 unique prompts produced extra
text. The remaining 51 replies used only A, B or F. Out of the 110
chronological reports, 77 had no correct answer in the reviewed menu.
The first comparison retains every invalid output and every failed job.

## Two robustness checks

1. Reparse the same responses by accepting the first standalone capital
   A–F. Ignore later text, even when it contradicts the first letter. This
   deliberately permissive interpretation is a sensitivity check and is
   unsafe as a replacement for the production contract.
2. Use the same Qwen3 0.6B Q4_K_M weights, decoding, 116 unique statistic
   requests, 1,024-token context and four-token response cap. Replace the
   menu of letters with the six statistic names. Supply one fixed plain
   example per operation, irrespective of the request or the date. Accept
   only one of the six words after whitespace trimming and case folding.
   Cache only the invariant system instruction. The [full prompt and
   parser](../experiments/formats.py) are fixed before this run.

For each condition, start calibration again on the original earlier reports,
with the identical intervention set, scoring rules, gates, 19 arms, seeds,
diagnostic and lifetime limits. Compute token allowances from the applicable
prompts. Preserve logical calls including cache hits. Report total costs
separately for each condition. No selection across interfaces is permitted
to change the main result. These are paired robustness checks on the same
work. They supply no new independent test tasks or model weights.
