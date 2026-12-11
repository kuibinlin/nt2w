# ADR-0007: Skip, before download, a video YouTube labels as neither English nor Chinese

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-011, under the owner's delegation ("use your own judgement"); the owner confirms at hand-over
- **Closes:** OD-15
- **Spec sections affected:** §16, §19.8

## Context

The download stage (WI-011) reads a video's details from YouTube before it downloads anything (spec §19.8). Among them is the spoken language as YouTube labels it: the language of the original audio track, else the language of the `-orig` automatic captions. NT2W transcribes English and Mandarin (FR-09); the specification left open whether a video labelled with some other language is skipped before download or downloaded and left to the recogniser (§16, OD-15). YouTube often gives no label at all, Chinese videos especially, and §19.8 already rules that a missing label never counts against a video.

## Options considered

| Option | For | Against |
|---|---|---|
| Skip before download when the label is neither English nor Chinese (chosen) | No download, no GPU time and no summary for content the product does not promise to handle; the segment rules (§19.7) and the evaluation (AC-09) cover English and Mandarin only; the skip is recorded, so nothing is lost and the video can be processed later if the policy changes | A wrong label skips a video that is really English or Mandarin; a mixed video labelled with a third language is skipped |
| Download and let the recogniser decide | Never skips on a wrong label; Qwen3-ASR recognises more languages than two | Spends download and GPU time on content outside FR-09; produces transcripts whose segment rules nobody has checked, or fails in the aligner only after the expensive work |
| A setting that chooses between the two | The operator decides per deployment | Two behaviours to test and document before anyone has asked for the second; can be added when someone does |

## Decision

The download stage refuses, before downloading, a video whose YouTube language label is present and is neither English nor Chinese. A label counts as English when its primary language subtag is `en`, and as Chinese when it is `zh` (any script or region, such as `zh-Hans` or `zh-TW`) or `cmn`. A missing label never refuses a video. The refusal is a permanent failure, not retried, with its own reason so that administrators can tell it from an error.

## Consequences

- Videos in other languages cost one details request and nothing more.
- A mislabelled video is skipped. The reason is visible to administrators; reprocessing it after a policy change is the explicit administrative action of FR-08.
- Cantonese labelled `yue` is skipped; Cantonese labelled `zh-HK` is attempted, because the label says Chinese.
- Changing the policy is a change to one set of language codes in `download/checks.py` and its test.

## How we will know it was wrong

Administrators find, in the recorded refusals, English or Mandarin videos skipped on a wrong label often enough to matter; or the owner wants channels in other languages followed. Either reopens this as a setting or as "attempt".
