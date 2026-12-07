import { InboxIcon } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { Button } from "@/shared/ui/button";
import { EmptyState } from "@/shared/ui/empty-state";

export const metadata: Metadata = { title: "Feed" };

// A placeholder until the feed is built (roadmap M4). The reading sample shows
// the reading type in English and Chinese, including the Chinese font fallback.
export default function HomePage() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Feed</h1>
      <div className="mt-6">
        <EmptyState
          icon={<InboxIcon />}
          title="Nothing to read yet"
          description="Summaries of new videos from the channels you follow will appear here."
          action={
            <Button asChild size="lg">
              <Link href="/channels">Follow a channel</Link>
            </Button>
          }
        />
      </div>

      <section aria-labelledby="reading-sample" className="mt-12">
        <h2 id="reading-sample" className="text-lg font-semibold">
          How summaries will read
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          A sample in English and Chinese, until the feed arrives.
        </p>
        <div className="mt-4 text-reading space-y-4">
          <p lang="en">
            Singapore has invested heavily in artificial intelligence over the
            past decade. The speaker argues that the next gains will come less
            from new models than from <mark>putting existing ones to work</mark>{" "}
            in hospitals, ports and schools, and that the region&apos;s mix of
            languages is an advantage rather than an obstacle.
          </p>
          <p lang="zh-Hans">
            新加坡在过去十年大力投资人工智能。演讲者认为，接下来的进步与其说来自新的模型，不如说来自把现有的模型用在医院、港口和学校里；东南亚多种语言并存，是优势而不是障碍。主持人还比较了
            GPT 和 Qwen 在普通话与 English 混合句子上的表现。
          </p>
        </div>
      </section>
    </>
  );
}
