export type VoiceIntent = "next" | "prev" | "repeat" | "check_pan" | null;

export function parseVoiceCommand(transcript: string): VoiceIntent {
  const text = transcript.toLowerCase().trim();
  if (!text) return null;
  if (text.includes("check with dadi") || text.includes("check pan") || text.includes("check my pan")) {
    return "check_pan";
  }
  if (text.includes("next step") || text === "next" || text.includes("aage")) {
    return "next";
  }
  if (text.includes("previous step") || text.includes("go back") || text === "previous") {
    return "prev";
  }
  if (text.includes("repeat") || text.includes("say again")) {
    return "repeat";
  }
  return null;
}
