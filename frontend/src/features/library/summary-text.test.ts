import { describe, expect, it } from "vitest";

import { summaryBlocks, summaryPreview } from "@/features/library/summary-text";

const ENGLISH = `Overview
The speaker argues that Singapore has invested heavily in AI.
Many companies already use it.

Key takeaways:
- Investment is rising.
- Adoption is broad.

**Important facts and arguments**
* The speaker says 40% of firms use AI.`;

const CHINESE = `## 概述
演讲者认为新加坡在人工智能上投入很多。

## 要点
• 投资在增加。
• 应用很广泛。`;

describe("summaryBlocks", () => {
  it("reads headings, paragraphs and bulleted lists, without their markup", () => {
    expect(summaryBlocks(ENGLISH)).toEqual([
      { kind: "heading", text: "Overview" },
      {
        kind: "paragraph",
        text: "The speaker argues that Singapore has invested heavily in AI.\nMany companies already use it.",
      },
      { kind: "heading", text: "Key takeaways" },
      {
        kind: "list",
        items: ["Investment is rising.", "Adoption is broad."],
      },
      { kind: "heading", text: "Important facts and arguments" },
      { kind: "list", items: ["The speaker says 40% of firms use AI."] },
    ]);
  });

  it("reads Chinese headings and bullets", () => {
    expect(summaryBlocks(CHINESE)).toEqual([
      { kind: "heading", text: "概述" },
      { kind: "paragraph", text: "演讲者认为新加坡在人工智能上投入很多。" },
      { kind: "heading", text: "要点" },
      { kind: "list", items: ["投资在增加。", "应用很广泛。"] },
    ]);
  });

  it("reads a first heading with its text on the same line", () => {
    expect(
      summaryBlocks("概述：新加坡投入很多。\n\n要点：\n- 投资在增加。"),
    ).toEqual([
      { kind: "heading", text: "概述" },
      { kind: "paragraph", text: "新加坡投入很多。" },
      { kind: "heading", text: "要点" },
      { kind: "list", items: ["投资在增加。"] },
    ]);
    expect(summaryBlocks("**Overview:** Ports automate.")).toEqual([
      { kind: "heading", text: "Overview" },
      { kind: "paragraph", text: "Ports automate." },
    ]);
  });

  it("keeps a summary with no headings as its paragraphs", () => {
    expect(
      summaryBlocks("A first sentence that is long enough.\n\nA second one."),
    ).toEqual([
      { kind: "paragraph", text: "A first sentence that is long enough." },
      { kind: "paragraph", text: "A second one." },
    ]);
  });

  it("never takes the last line, or a sentence, for a heading", () => {
    expect(summaryBlocks("It ends.\nShort last line")).toEqual([
      { kind: "paragraph", text: "It ends.\nShort last line" },
    ]);
  });

  it("keeps markup in the text as text", () => {
    const text = "<b>Overview</b> of <script>alert(1)</script> things.";
    expect(summaryBlocks(text)).toEqual([{ kind: "paragraph", text }]);
  });
});

describe("summaryPreview", () => {
  it("is the overview, without its heading", () => {
    expect(summaryPreview(ENGLISH)).toBe(
      "The speaker argues that Singapore has invested heavily in AI.\nMany companies already use it.",
    );
    expect(summaryPreview(CHINESE)).toBe(
      "演讲者认为新加坡在人工智能上投入很多。",
    );
  });

  it("is the whole text when it has no parts", () => {
    expect(summaryPreview("Just one paragraph.")).toBe("Just one paragraph.");
  });
});
