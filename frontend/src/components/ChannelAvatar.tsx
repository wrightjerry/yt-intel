"use client";

import { useState } from "react";

export function ChannelAvatar({
  src,
  title,
  size = 36,
}: {
  src: string | null;
  title: string;
  size?: number;
}) {
  const [failed, setFailed] = useState(false);
  const initial = (title.trim()[0] || "?").toUpperCase();

  if (!src || failed) {
    return (
      <div
        className="flex shrink-0 items-center justify-center rounded-full bg-line font-mono text-xs text-paper/80"
        style={{ width: size, height: size }}
        aria-hidden
      >
        {initial}
      </div>
    );
  }

  return (
    // Google user-content CDNs 429 when Referer is localhost.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt=""
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="shrink-0 rounded-full object-cover"
      style={{ width: size, height: size }}
    />
  );
}
