import { describe, expect, it } from "vitest";
import { parseVoiceCommand } from "../voiceCommands";

describe("parseVoiceCommand", () => {
  it("recognizes step navigation and Check with Dadi intents", () => {
    expect(parseVoiceCommand("next step")).toBe("next");
    expect(parseVoiceCommand("previous step")).toBe("prev");
    expect(parseVoiceCommand("repeat")).toBe("repeat");
    expect(parseVoiceCommand("Hey check with Dadi now")).toBe("check_pan");
  });

  it("returns null for unrelated speech", () => {
    expect(parseVoiceCommand("pass the spoon")).toBeNull();
  });
});
