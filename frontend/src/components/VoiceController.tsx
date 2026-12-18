"use client";

import { useEffect, useState } from "react";
import { Button, Card, Stack, Typography } from "@mui/material";
import CameraAltIcon from "@mui/icons-material/CameraAlt";
import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import MicIcon from "@mui/icons-material/Mic";
import MicOffIcon from "@mui/icons-material/MicOff";
import ReplayIcon from "@mui/icons-material/Replay";
import { parseVoiceCommand } from "@/lib/voiceCommands";

interface VoiceControllerProps {
  canPrev: boolean;
  canNext: boolean;
  onPrev: () => void;
  onNext: () => void;
  onRepeat: () => void;
  onCheckPan: () => void;
}

interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  start: () => void;
  stop: () => void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
}

export function VoiceController({
  canPrev,
  canNext,
  onPrev,
  onNext,
  onRepeat,
  onCheckPan,
}: VoiceControllerProps) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [lastHeard, setLastHeard] = useState<string | null>(null);

  useEffect(() => {
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    setSupported(Boolean(win.SpeechRecognition || win.webkitSpeechRecognition));
  }, []);

  useEffect(() => {
    if (!listening) return;
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const SpeechRec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SpeechRec) return;

    const rec = new SpeechRec();
    rec.continuous = true;
    rec.interimResults = false;
    rec.lang = "en-IN";
    rec.onresult = (event) => {
      const last = event.results[event.results.length - 1];
      const transcript = last?.[0]?.transcript ?? "";
      setLastHeard(transcript);
      const intent = parseVoiceCommand(transcript);
      if (intent === "next" && canNext) onNext();
      else if (intent === "prev" && canPrev) onPrev();
      else if (intent === "repeat") onRepeat();
      else if (intent === "check_pan") onCheckPan();
    };
    rec.onerror = () => setListening(false);
    rec.start();
    return () => rec.stop();
  }, [listening, canPrev, canNext, onPrev, onNext, onRepeat, onCheckPan]);

  return (
    <Card
      sx={{
        p: 1,
        borderRadius: 999,
        bgcolor: "rgba(255, 253, 248, 0.96)",
        backdropFilter: "blur(12px)",
        boxShadow: "0 10px 30px rgba(42, 30, 23, 0.14)",
        border: "1px solid rgba(120, 74, 38, 0.16)",
      }}
    >
      <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 0.5 }}>
        <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
          <Button
            variant="text"
            size="small"
            disabled={!canPrev}
            startIcon={<ChevronLeftIcon />}
            onClick={onPrev}
            sx={{ color: "text.secondary", minWidth: 0, px: 1, fontSize: 12 }}
          >
            Prev
          </Button>
          <Button
            variant="text"
            size="small"
            onClick={onRepeat}
            sx={{ color: "text.secondary", minWidth: 0, px: 1, fontSize: 12 }}
            title="Repeat step"
          >
            <ReplayIcon fontSize="small" />
          </Button>
          <Button
            variant="outlined"
            size="small"
            disabled={!canNext}
            endIcon={<ChevronRightIcon />}
            onClick={onNext}
            sx={{ borderColor: "rgba(120, 74, 38, 0.16)", color: "text.primary", bgcolor: "#faf6ee", minWidth: 0, px: 1.25, fontSize: 12 }}
          >
            Next
          </Button>
          <Button
            variant="contained"
            color="success"
            size="small"
            startIcon={<CameraAltIcon />}
            onClick={onCheckPan}
            sx={{ px: 1.5, fontSize: 12, whiteSpace: "nowrap" }}
          >
            Pan
          </Button>
        </Stack>

        {supported && (
          <Button
            variant={listening ? "contained" : "outlined"}
            color={listening ? "success" : "primary"}
            size="small"
            onClick={() => setListening((v) => !v)}
            title={listening ? "Voice On" : "Voice Mode"}
            sx={{
              minWidth: 36,
              px: 1.25,
              ...(!listening ? { borderColor: "rgba(120, 74, 38, 0.16)", bgcolor: "#faf6ee" } : {}),
            }}
          >
            {listening ? <MicIcon fontSize="small" /> : <MicOffIcon fontSize="small" />}
          </Button>
        )}
      </Stack>
      {lastHeard && (
        <Typography variant="caption" color="text.secondary" sx={{ display: "block", textAlign: "center", mt: 0.5, px: 1 }}>
          Heard: &ldquo;{lastHeard}&rdquo;
        </Typography>
      )}
    </Card>
  );
}
