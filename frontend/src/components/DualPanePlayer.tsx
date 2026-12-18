"use client";

import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import CameraAltIcon from "@mui/icons-material/CameraAlt";
import EditOutlinedIcon from "@mui/icons-material/EditOutlined";
import LocalFireDepartmentIcon from "@mui/icons-material/LocalFireDepartment";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import SaveIcon from "@mui/icons-material/Save";
import TranslateIcon from "@mui/icons-material/Translate";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import type { IngredientItem, RecipeStep } from "@/lib/types";

interface DualPanePlayerProps {
  step: RecipeStep;
  ingredients?: IngredientItem[];
  onSaveOverride: (stepNumber: number, customAction: string, customNote: string) => Promise<void>;
  onOpenCheckPan: () => void;
}

const CONFIDENCE_CHIP: Record<string, "success" | "warning" | "error"> = {
  high: "success",
  medium: "warning",
  low: "error",
};

export function DualPanePlayer({
  step,
  ingredients = [],
  onSaveOverride,
  onOpenCheckPan,
}: DualPanePlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [checkedCues, setCheckedCues] = useState<Record<string, boolean>>({});
  const [showOriginalFirst, setShowOriginalFirst] = useState(false);
  const [editing, setEditing] = useState(false);
  const [customAction, setCustomAction] = useState(
    step.user_override?.custom_action ?? step.translated_action
  );
  const [customNote, setCustomNote] = useState(step.user_override?.custom_note ?? "");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setCheckedCues({});
    setEditing(false);
    setCustomAction(step.user_override?.custom_action ?? step.translated_action);
    setCustomNote(step.user_override?.custom_note ?? "");
  }, [step]);

  useEffect(() => {
    const vid = videoRef.current;
    if (!vid) return;
    vid.currentTime = step.start_sec;
    const onTimeUpdate = () => {
      if (vid.currentTime >= step.end_sec || vid.currentTime < step.start_sec) {
        vid.currentTime = step.start_sec;
      }
    };
    vid.addEventListener("timeupdate", onTimeUpdate);
    return () => vid.removeEventListener("timeupdate", onTimeUpdate);
  }, [step.start_sec, step.end_sec, step.clip_video_url]);

  const optionalSwaps = ingredients.filter((i) => i.optional);
  const activeAction = step.user_override?.custom_action || step.translated_action;
  const confLabel = step.confidence.charAt(0).toUpperCase() + step.confidence.slice(1);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSaveOverride(step.step_number, customAction, customNote);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Stack spacing={2}>
      <Alert
        severity="warning"
        icon={<LocalFireDepartmentIcon fontSize="small" />}
        sx={{
          borderRadius: 4,
          bgcolor: "#fffbeb",
          border: "1px solid #fde68a",
          color: "#78350f",
          fontSize: 12,
        }}
      >
        Advisory only. Keep clear of hot oil splatter and open flames; never leave pan unattended.
      </Alert>

      <Stack spacing={2}>
        {/* TOP CARD: Looping Video Window + Target Benchmark */}
        <Card>
          <CardContent sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
                <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600 }}>
                  Clip {step.clip_index} • {step.start_sec.toFixed(1)}s – {step.end_sec.toFixed(1)}s
                </Typography>
                <Chip
                  label={step.phase}
                  size="small"
                  sx={{ textTransform: "capitalize", bgcolor: "#f5efe6", color: "#7d6b5d" }}
                />
              </Stack>

              {step.clip_video_url && !step.clip_video_url.startsWith("s3://") ? (
                <Box
                  component="video"
                  ref={videoRef}
                  src={step.clip_video_url}
                  controls
                  autoPlay
                  muted
                  playsInline
                  sx={{ width: "100%", aspectRatio: "16/9", borderRadius: 4, bgcolor: "#1c1917", objectFit: "cover" }}
                />
              ) : (
                <Box
                  sx={{
                    position: "relative",
                    aspectRatio: "16/9",
                    borderRadius: 4,
                    overflow: "hidden",
                    bgcolor: "#1c1917",
                  }}
                >
                  {step.reference_frame_url && !step.reference_frame_url.startsWith("s3://") && (
                    <Box
                      component="img"
                      src={step.reference_frame_url}
                      alt={step.visual_cue_label}
                      sx={{ width: "100%", height: "100%", objectFit: "cover", opacity: 0.65 }}
                    />
                  )}
                  <Box
                    sx={{
                      position: "absolute",
                      inset: 0,
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      justifyContent: "center",
                      bgcolor: "rgba(0,0,0,0.25)",
                      gap: 1,
                    }}
                  >
                    <Box
                      sx={{
                        width: 48,
                        height: 48,
                        borderRadius: "50%",
                        bgcolor: "rgba(255,255,255,0.95)",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        boxShadow: 3,
                      }}
                    >
                      <PlayArrowIcon sx={{ color: "#111111", fontSize: 28 }} />
                    </Box>
                    <Chip
                      label={`Step Loop • ${step.start_sec.toFixed(1)}s – ${step.end_sec.toFixed(1)}s`}
                      size="small"
                      sx={{ bgcolor: "rgba(0,0,0,0.75)", color: "#ffffff" }}
                    />
                  </Box>
                </Box>
              )}

              <Paper
                variant="outlined"
                sx={{ p: 1.5, borderRadius: 4, bgcolor: "#f7f0e4", borderColor: "rgba(120, 74, 38, 0.14)" }}
              >
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: 1 }}>
                  <Stack direction="row" spacing={0.75} sx={{ alignItems: "center" }}>
                    <AutoAwesomeIcon sx={{ fontSize: 15, color: "text.secondary" }} />
                    <Typography variant="caption" sx={{ fontWeight: 600 }}>
                      Target: {step.visual_cue_label}
                    </Typography>
                  </Stack>
                  {step.trigger_type !== "sensory_transition" && (
                    <Chip label="Visual Scale" size="small" variant="outlined" sx={{ height: 22, fontSize: 11 }} />
                  )}
                </Stack>
                {step.reference_frame_url && !step.reference_frame_url.startsWith("s3://") ? (
                  <Box
                    component="img"
                    src={step.reference_frame_url}
                    alt={step.visual_cue_label}
                    sx={{ width: "100%", height: 170, borderRadius: 3, objectFit: "cover" }}
                  />
                ) : (
                  <Box
                    sx={{
                      height: 112,
                      borderRadius: 3,
                      border: "1px dashed #d6d3d1",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <Typography variant="caption" color="text.secondary">
                      Visual benchmark ready after clip processing
                    </Typography>
                  </Box>
                )}
              </Paper>
            </CardContent>
          </Card>

        {/* BOTTOM CARD: Instruction, Quote, Confidence/Review, Checklist */}
        <Card>
          <CardContent
            sx={{
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              gap: 2,
            }}
          >
              <Stack spacing={2}>
                <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: "wrap", alignItems: "center" }}>
                  <Chip
                    label={`Est. • ${confLabel} confidence`}
                    size="small"
                    color={CONFIDENCE_CHIP[step.confidence] ?? "warning"}
                    variant="outlined"
                  />
                  {step.needs_review && (
                    <Chip
                      icon={<WarningAmberIcon />}
                      label={`Needs Check${step.review_reasons?.length ? ` (${step.review_reasons.join(", ")})` : ""}`}
                      size="small"
                      color="error"
                      variant="outlined"
                    />
                  )}
                  <Box sx={{ ml: "auto" }}>
                    <Button
                      size="small"
                      variant="outlined"
                      startIcon={<TranslateIcon fontSize="small" />}
                      onClick={() => setShowOriginalFirst((v) => !v)}
                      sx={{ borderColor: "#e7e5e4", color: "text.primary", fontSize: 11 }}
                    >
                      {showOriginalFirst ? "English" : "Original"}
                    </Button>
                  </Box>
                </Stack>

                {!editing ? (
                  <Stack spacing={1.5}>
                    <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "flex-start", gap: 1.5 }}>
                      <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.35 }}>
                        {showOriginalFirst ? `“${step.original_quote}”` : activeAction}
                      </Typography>
                      <Button
                        size="small"
                        startIcon={<EditOutlinedIcon fontSize="small" />}
                        onClick={() => setEditing(true)}
                        sx={{ flexShrink: 0, bgcolor: "#f5f5f4", color: "text.secondary" }}
                      >
                        Override
                      </Button>
                    </Stack>

                    <Box
                      sx={{
                        borderLeft: "3px solid #c25934",
                        bgcolor: "#fdf8ee",
                        px: 1.75,
                        py: 1,
                        borderRadius: "0 12px 12px 0",
                      }}
                    >
                      <Typography
                        className="font-dadi-note"
                        variant="body2"
                        sx={{ color: "#5c4033", lineHeight: 1.4 }}
                      >
                        {showOriginalFirst ? activeAction : `“${step.original_quote}”`}
                      </Typography>
                    </Box>

                    {step.user_override?.custom_note && (
                      <Typography variant="caption" color="text.primary" sx={{ fontWeight: 600 }}>
                        Note: {step.user_override.custom_note}
                      </Typography>
                    )}
                  </Stack>
                ) : (
                  <Paper variant="outlined" sx={{ p: 2, borderRadius: 4, bgcolor: "#fafaf9" }}>
                    <Stack spacing={1.5}>
                      <TextField
                        label="Custom Action"
                        size="small"
                        fullWidth
                        value={customAction}
                        onChange={(e) => setCustomAction(e.target.value)}
                      />
                      <TextField
                        label="Kitchen Note"
                        size="small"
                        fullWidth
                        value={customNote}
                        onChange={(e) => setCustomNote(e.target.value)}
                      />
                      <Stack direction="row" spacing={1}>
                        <Button
                          variant="contained"
                          size="small"
                          disabled={saving}
                          startIcon={<SaveIcon />}
                          onClick={handleSave}
                        >
                          {saving ? "Saving..." : "Save"}
                        </Button>
                        <Button size="small" variant="outlined" onClick={() => setEditing(false)}>
                          Cancel
                        </Button>
                      </Stack>
                    </Stack>
                  </Paper>
                )}

                <Box>
                  <Typography
                    variant="overline"
                    sx={{ fontWeight: 700, color: "text.secondary", letterSpacing: 1 }}
                  >
                    Sensory Checklist (Tap to check off)
                  </Typography>
                  <Stack spacing={1} sx={{ mt: 0.5 }}>
                    {step.sensory_checklist.map((cue) => {
                      const checked = !!checkedCues[cue];
                      return (
                        <Paper
                          key={cue}
                          variant="outlined"
                          onClick={() => setCheckedCues((prev) => ({ ...prev, [cue]: !prev[cue] }))}
                          sx={{
                            display: "flex",
                            alignItems: "center",
                            minHeight: 44,
                            px: 1.25,
                            py: 1,
                            borderRadius: 3,
                            cursor: "pointer",
                            bgcolor: checked ? "#ecfdf5" : "#faf6ee",
                            borderColor: checked ? "#a7f3d0" : "rgba(120, 74, 38, 0.14)",
                          }}
                        >
                          <Checkbox checked={checked} size="small" color="success" sx={{ p: 0.5, mr: 1 }} />
                          <Typography
                            variant="caption"
                            sx={{
                              fontWeight: 500,
                              textDecoration: checked ? "line-through" : "none",
                              color: checked ? "#065f46" : "text.primary",
                            }}
                          >
                            {cue}
                          </Typography>
                        </Paper>
                      );
                    })}
                  </Stack>
                </Box>

                {optionalSwaps.length > 0 && (
                  <Stack direction="row" spacing={0.75} useFlexGap sx={{ flexWrap: "wrap" }}>
                    {optionalSwaps.map((item) => (
                      <Chip
                        key={item.name}
                        label={`Optional swap: ${item.name}`}
                        size="small"
                        sx={{ bgcolor: "#f5f5f4", fontSize: 11 }}
                      />
                    ))}
                  </Stack>
                )}
              </Stack>

              <Button
                variant="contained"
                color="success"
                fullWidth
                size="large"
                startIcon={<CameraAltIcon />}
                onClick={onOpenCheckPan}
                sx={{ py: 1.4 }}
              >
                Check with Dadi (Verify Pan)
              </Button>
            </CardContent>
          </Card>
      </Stack>
    </Stack>
  );
}
