"use client";

import { useRef, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  Dialog,
  DialogContent,
  Divider,
  IconButton,
  LinearProgress,
  Paper,
  Stack,
  Typography,
} from "@mui/material";
import CameraAltIcon from "@mui/icons-material/CameraAlt";
import CenterFocusStrongIcon from "@mui/icons-material/CenterFocusStrong";
import CheckIcon from "@mui/icons-material/Check";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutlineOutlined";
import CloseIcon from "@mui/icons-material/Close";
import LocalFireDepartmentIcon from "@mui/icons-material/LocalFireDepartment";
import PhotoLibraryOutlinedIcon from "@mui/icons-material/PhotoLibraryOutlined";
import ReplayIcon from "@mui/icons-material/Replay";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import { checkPan } from "@/lib/api";
import { resizeImageToBase64 } from "@/lib/imageResizer";
import type { PanCheckResponse, RecipeStep } from "@/lib/types";

interface CheckWithDadiModalProps {
  recipeId: string;
  step: RecipeStep;
  open: boolean;
  onClose: () => void;
  onSpeak?: (text: string) => void;
}

const STATUS_PILL: Record<string, { bg: string; fg: string; label: string }> = {
  ready: { bg: "#dcfce7", fg: "#15803d", label: "Ready" },
  keep_cooking: { bg: "#fef3c7", fg: "#b45309", label: "Keep Cooking" },
  needs_adjustment: { bg: "#fee2e2", fg: "#b91c1c", label: "Adjust" },
  unclear: { bg: "#f4f4f5", fg: "#52525b", label: "Unclear" },
};

export function CheckWithDadiModal({
  recipeId,
  step,
  open,
  onClose,
  onSpeak,
}: CheckWithDadiModalProps) {
  const [loading, setLoading] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [result, setResult] = useState<PanCheckResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showTargetOverlay, setShowTargetOverlay] = useState(false);
  const cameraInputRef = useRef<HTMLInputElement | null>(null);
  const galleryInputRef = useRef<HTMLInputElement | null>(null);

  const handleFile = async (file: File) => {
    setError(null);
    setResult(null);
    setPreviewUrl(URL.createObjectURL(file));
    setLoading(true);
    try {
      const b64 = await resizeImageToBase64(file, 1024);
      const res = await checkPan({
        recipe_id: recipeId,
        step_number: step.step_number,
        image_base64: b64,
      });
      setResult(res);
      if (onSpeak && res.coach_message) {
        onSpeak(res.coach_message);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify pan photo.");
    } finally {
      setLoading(false);
    }
  };

  const resetCapture = () => {
    setPreviewUrl(null);
    setResult(null);
    setError(null);
  };

  const statusStyle = result ? STATUS_PILL[result.status] ?? STATUS_PILL.unclear : null;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      fullWidth
      maxWidth="xs"
      sx={{
        "& .MuiDialog-container": {
          alignItems: "flex-end",
        },
      }}
      slotProps={{
        paper: {
          sx: {
            m: 0,
            width: "100%",
            maxWidth: 460,
            maxHeight: "92vh",
            borderRadius: "28px 28px 0 0",
            bgcolor: "#faf6ee",
            backgroundImage: "none",
            overflow: "hidden",
          },
        },
      }}
    >
      {/* iOS Sheet Drag Handle & Header */}
      <Box sx={{ pt: 1.25, px: 2, pb: 1 }}>
        <Box sx={{ width: 36, height: 4, borderRadius: 999, bgcolor: "#d4d4d8", mx: "auto", mb: 1.5 }} />
        <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
          <IconButton
            onClick={onClose}
            size="small"
            sx={{
              width: 36,
              height: 36,
              bgcolor: "#fffdf8",
              boxShadow: "0 1px 4px rgba(42, 30, 23, 0.10)",
            }}
          >
            <CloseIcon fontSize="small" />
          </IconButton>

          <Typography variant="subtitle1" sx={{ fontWeight: 700, fontSize: 16 }}>
            Check with Dadi
          </Typography>

          <IconButton
            onClick={result ? onClose : () => cameraInputRef.current?.click()}
            size="small"
            sx={{
              width: 36,
              height: 36,
              bgcolor: result ? "#1e7a4c" : "#fffdf8",
              color: result ? "#ffffff" : "text.primary",
              boxShadow: "0 1px 4px rgba(42, 30, 23, 0.10)",
              "&:hover": { bgcolor: result ? "#166534" : "#f7f0e4" },
            }}
          >
            {result ? <CheckIcon fontSize="small" /> : <CameraAltIcon fontSize="small" />}
          </IconButton>
        </Stack>
      </Box>

      <DialogContent sx={{ px: 2, pt: 1, pb: 2.5 }}>
        <input
          ref={cameraInputRef}
          type="file"
          accept="image/*"
          capture="environment"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleFile(f);
          }}
        />
        <input
          ref={galleryInputRef}
          type="file"
          accept="image/*"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleFile(f);
          }}
        />

        {!previewUrl ? (
          /* Camera Viewfinder Mode (Screenshot 1 inspired) */
          <Stack spacing={2.5}>
            <Box
              onClick={() => cameraInputRef.current?.click()}
              sx={{
                position: "relative",
                aspectRatio: "4 / 5",
                borderRadius: 5,
                overflow: "hidden",
                bgcolor: "#1c1917",
                cursor: "pointer",
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {showTargetOverlay && step.reference_frame_url && !step.reference_frame_url.startsWith("s3://") && (
                <Box
                  component="img"
                  src={step.reference_frame_url}
                  alt={step.visual_cue_label}
                  sx={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", opacity: 0.4 }}
                />
              )}

              {/* Top-right safety indicator */}
              <Paper
                elevation={0}
                sx={{
                  position: "absolute",
                  top: 12,
                  right: 12,
                  width: 34,
                  height: 34,
                  borderRadius: "50%",
                  bgcolor: "rgba(255,255,255,0.85)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <LocalFireDepartmentIcon sx={{ fontSize: 18, color: "#d97706" }} />
              </Paper>

              {/* Green corner scan frame */}
              <Box
                sx={{
                  position: "relative",
                  width: 170,
                  height: 170,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  textAlign: "center",
                  px: 2,
                }}
              >
                <Box sx={{ position: "absolute", top: 0, left: 0, width: 22, height: 22, borderTop: "3px solid #22c55e", borderLeft: "3px solid #22c55e", borderTopLeftRadius: 6 }} />
                <Box sx={{ position: "absolute", top: 0, right: 0, width: 22, height: 22, borderTop: "3px solid #22c55e", borderRight: "3px solid #22c55e", borderTopRightRadius: 6 }} />
                <Box sx={{ position: "absolute", bottom: 0, left: 0, width: 22, height: 22, borderBottom: "3px solid #22c55e", borderLeft: "3px solid #22c55e", borderBottomLeftRadius: 6 }} />
                <Box sx={{ position: "absolute", bottom: 0, right: 0, width: 22, height: 22, borderBottom: "3px solid #22c55e", borderRight: "3px solid #22c55e", borderBottomRightRadius: 6 }} />

                <CameraAltIcon sx={{ color: "rgba(255,255,255,0.9)", fontSize: 32, mb: 1 }} />
                <Typography variant="caption" sx={{ color: "#ffffff", fontWeight: 600 }}>
                  Point at your pan or bowl
                </Typography>
                <Typography variant="caption" sx={{ color: "rgba(255,255,255,0.65)", fontSize: 10, mt: 0.25 }}>
                  Keep clear of steam & flames
                </Typography>
              </Box>

              {/* Bottom viewfinder pill */}
              <Stack
                direction="row"
                spacing={1}
                sx={{
                  position: "absolute",
                  bottom: 14,
                  alignItems: "center",
                  bgcolor: "rgba(0,0,0,0.55)",
                  backdropFilter: "blur(8px)",
                  px: 1.5,
                  py: 0.5,
                  borderRadius: 999,
                }}
              >
                <Typography variant="caption" sx={{ color: "#facc15", fontWeight: 700, fontSize: 11 }}>
                  Step {step.step_number}
                </Typography>
                <Typography variant="caption" sx={{ color: "rgba(255,255,255,0.85)", fontSize: 11 }}>
                  {step.visual_cue_label}
                </Typography>
              </Stack>
            </Box>

            {/* Bottom Shutter Bar */}
            <Stack direction="row" sx={{ justifyContent: "space-around", alignItems: "center", px: 2 }}>
              <IconButton
                onClick={() => galleryInputRef.current?.click()}
                sx={{
                  width: 44,
                  height: 44,
                  bgcolor: "#ffffff",
                  boxShadow: "0 1px 4px rgba(0,0,0,0.08)",
                }}
              >
                <PhotoLibraryOutlinedIcon fontSize="small" />
              </IconButton>

              <IconButton
                onClick={() => cameraInputRef.current?.click()}
                sx={{
                  width: 64,
                  height: 64,
                  p: 0.5,
                  border: "2.5px solid #1e7a4c",
                  bgcolor: "transparent",
                }}
              >
                <Box sx={{ width: "100%", height: "100%", borderRadius: "50%", bgcolor: "#1e7a4c" }} />
              </IconButton>

              <IconButton
                onClick={() => setShowTargetOverlay((v) => !v)}
                sx={{
                  width: 44,
                  height: 44,
                  bgcolor: showTargetOverlay ? "#dcfce7" : "#e8f5e9",
                  color: "#16a34a",
                }}
              >
                <CenterFocusStrongIcon fontSize="small" />
              </IconButton>
            </Stack>
          </Stack>
        ) : (
          /* Post-Capture Analysis View (Screenshots 4 & 5 inspired) */
          <Stack spacing={1.75}>
            <Box
              component="img"
              src={previewUrl}
              alt="Your pan"
              sx={{ width: "100%", height: 170, objectFit: "cover", borderRadius: 4 }}
            />

            <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
              <Chip
                label={`Step ${step.step_number} • ${step.visual_cue_label}`}
                size="small"
                sx={{ bgcolor: "#ffffff", border: "1px solid rgba(0,0,0,0.06)", fontSize: 11 }}
              />
              <Chip
                icon={<ReplayIcon sx={{ fontSize: "14px !important" }} />}
                label="Retake"
                size="small"
                onClick={resetCapture}
                sx={{ bgcolor: "#ffffff", border: "1px solid rgba(0,0,0,0.06)", fontSize: 11, cursor: "pointer" }}
              />
            </Stack>

            {loading && <LinearProgress color="success" sx={{ borderRadius: 999 }} />}

            {error && (
              <Alert severity="error" sx={{ borderRadius: 3 }}>
                {error}
              </Alert>
            )}

            {result && statusStyle && (
              <>
                {/* Main Coach Summary Card */}
                <Paper elevation={0} sx={{ p: 2, borderRadius: 4, bgcolor: "#ffffff", border: "1px solid rgba(0,0,0,0.05)" }}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 700, lineHeight: 1.35 }}>
                    {result.coach_message}
                  </Typography>
                  <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.75 }}>
                    Next: {result.next_action}
                  </Typography>
                  <Divider sx={{ my: 1.5 }} />
                  <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: "wrap" }}>
                    <Chip
                      label={statusStyle.label}
                      size="small"
                      sx={{ bgcolor: statusStyle.bg, color: statusStyle.fg, fontSize: 11, height: 24 }}
                    />
                    <Chip
                      label={`${Math.round(result.readiness_score * 100)}% match`}
                      size="small"
                      sx={{ bgcolor: "#fef3c7", color: "#b45309", fontSize: 11, height: 24 }}
                    />
                    {result.estimated_wait_sec > 0 && (
                      <Chip
                        label={`~${result.estimated_wait_sec}s wait`}
                        size="small"
                        sx={{ bgcolor: "#ffedd5", color: "#c2410c", fontSize: 11, height: 24 }}
                      />
                    )}
                  </Stack>
                </Paper>

                {/* Detected Checklist Card (Screenshot 4/5 Detected foods list style) */}
                {result.checklist_evaluation && result.checklist_evaluation.length > 0 && (
                  <Box>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600, px: 0.5, mb: 0.75, display: "block" }}>
                      Visual checklist
                    </Typography>
                    <Paper elevation={0} sx={{ borderRadius: 4, bgcolor: "#ffffff", border: "1px solid rgba(0,0,0,0.05)", overflow: "hidden" }}>
                      {result.checklist_evaluation.map((item, idx) => (
                        <Box key={item.cue}>
                          {idx > 0 && <Divider />}
                          <Stack direction="row" spacing={1.5} sx={{ p: 1.5, alignItems: "center" }}>
                            <Box
                              sx={{
                                width: 38,
                                height: 38,
                                borderRadius: 3,
                                bgcolor: item.state === "met" ? "#ecfdf5" : "#fffbeb",
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "center",
                                flexShrink: 0,
                              }}
                            >
                              {item.state === "met" ? (
                                <CheckCircleOutlineIcon color="success" fontSize="small" />
                              ) : (
                                <WarningAmberIcon color="warning" fontSize="small" />
                              )}
                            </Box>
                            <Box sx={{ flex: 1, minWidth: 0 }}>
                              <Typography variant="body2" sx={{ fontWeight: 600, fontSize: 13 }}>
                                {item.cue}
                              </Typography>
                              <Typography variant="caption" color="text.secondary" sx={{ display: "block" }}>
                                {item.note || item.state}
                              </Typography>
                            </Box>
                            <Chip
                              label={item.state === "met" ? "Met" : "Check"}
                              size="small"
                              sx={{
                                height: 22,
                                fontSize: 11,
                                bgcolor: item.state === "met" ? "#dcfce7" : "#fef3c7",
                                color: item.state === "met" ? "#15803d" : "#b45309",
                              }}
                            />
                          </Stack>
                        </Box>
                      ))}
                    </Paper>
                  </Box>
                )}

                <Typography variant="caption" color="text.secondary" sx={{ textAlign: "center", px: 1 }}>
                  {result.safety_note}
                </Typography>
              </>
            )}
          </Stack>
        )}
      </DialogContent>
    </Dialog>
  );
}
