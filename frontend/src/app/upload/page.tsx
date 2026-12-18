"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  Container,
  Divider,
  FormControlLabel,
  IconButton,
  InputBase,
  MenuItem,
  Paper,
  Select,
  Stack,
  Typography,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import CloudUploadIcon from "@mui/icons-material/CloudUpload";
import ReplayIcon from "@mui/icons-material/Replay";
import VerifiedUserIcon from "@mui/icons-material/VerifiedUser";
import { IngredientSticker } from "@/components/IngredientSticker";
import {
  createRecipe,
  finalizeRecipe,
  getJobStatus,
  requestUploadUrl,
  uploadClipDirectToS3,
} from "@/lib/api";
import type { ClipJobStatus } from "@/lib/types";

interface ClipItem {
  clipIndex: number;
  fileName: string;
  jobId: string;
  status: ClipJobStatus["status"] | "uploading";
  error?: string | null;
}

const SUGGESTIONS = [
  "Dadi's Gajar Ka Halwa",
  "Maa's Dal Tadka",
  "Nani's Aloo Paratha",
  "Sunday Paneer Bhurji",
];

function UploadContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [title, setTitle] = useState(searchParams.get("title") ?? "");
  const [language, setLanguage] = useState("hinglish");
  const [recipeId, setRecipeId] = useState<string | null>(searchParams.get("recipeId"));
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [clips, setClips] = useState<ClipItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const activeJobs = clips.filter((c) =>
      ["uploaded", "transcribing", "analyzing"].includes(c.status)
    );
    if (activeJobs.length === 0) return;

    const timer = setInterval(async () => {
      for (const job of activeJobs) {
        try {
          const res = await getJobStatus(job.jobId);
          setClips((prev) =>
            prev.map((c) =>
              c.jobId === job.jobId ? { ...c, status: res.status, error: res.error } : c
            )
          );
        } catch {
          // Ignore transient poll errors
        }
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [clips]);

  const handleCreateDraft = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!title.trim()) {
      setError("Please enter a recipe title first.");
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const res = await createRecipe(title.trim(), language);
      setRecipeId(res.recipe_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create recipe draft.");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadClip = async (file: File) => {
    if (!recipeId) return;
    if (!consentAccepted) {
      setError("Please accept the third-party AI processing consent notice before uploading.");
      return;
    }
    if (file.size > 209_715_200) {
      setError("Clip exceeds maximum size of 200 MB.");
      return;
    }
    setError(null);
    setBusy(true);
    const clipIndex = clips.length + 1;
    try {
      const urlRes = await requestUploadUrl(recipeId, {
        clip_index: clipIndex,
        content_type: file.type || "video/mp4",
        file_size_bytes: file.size,
        duration_sec: 120,
        consent_accepted: true,
      });
      setClips((prev) => [
        ...prev,
        { clipIndex, fileName: file.name, jobId: urlRes.job_id, status: "uploading" },
      ]);
      await uploadClipDirectToS3(urlRes.upload_url, file);
      setClips((prev) =>
        prev.map((c) => (c.jobId === urlRes.job_id ? { ...c, status: "uploaded" } : c))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Clip upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleFinalize = async () => {
    if (!recipeId) return;
    setBusy(true);
    setError(null);
    try {
      await finalizeRecipe(recipeId);
      router.push(`/cook-along/${recipeId}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to finalize recipe.");
    } finally {
      setBusy(false);
    }
  };

  const allReady =
    clips.length > 0 &&
    clips.every((c) => c.status === "clip_ready" || c.status === "needs_review");

  return (
    <Container maxWidth={false} sx={{ maxWidth: 460, mx: "auto", minHeight: "100vh", px: 2, pt: 2.5, pb: 18 }}>
      <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: 4 }}>
        <IconButton
          component={Link}
          href="/"
          sx={{ bgcolor: "#fffdf8", border: "1px solid rgba(120, 74, 38, 0.14)" }}
        >
          <ArrowBackIcon fontSize="small" />
        </IconButton>
        <IconButton
          onClick={() => {
            setRecipeId(null);
            setClips([]);
            setError(null);
          }}
          sx={{ bgcolor: "#fffdf8", border: "1px solid rgba(120, 74, 38, 0.14)" }}
        >
          <ReplayIcon fontSize="small" />
        </IconButton>
      </Stack>

      {error && (
        <Alert severity="error" sx={{ mb: 2.5, borderRadius: 4 }}>
          {error}
        </Alert>
      )}

      {!recipeId ? (
        <Stack sx={{ alignItems: "center", textAlign: "center", py: 5 }}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", mb: 4 }}>
            <Paper
              elevation={1}
              sx={{ width: 34, height: 34, borderRadius: "50%", display: "flex", alignItems: "center", justifyContent: "center", mt: -8 }}
            >
              <AddIcon fontSize="small" color="action" />
            </Paper>
            <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5 }}>
              <IngredientSticker name="Gajar" tilt="left" compact />
              <IngredientSticker name="Tomato" tilt="right" compact />
              <IngredientSticker name="Paneer" tilt="right" compact />
              <IngredientSticker name="Ghee" tilt="left" compact />
            </Box>
            <Paper
              elevation={1}
              sx={{ width: 34, height: 34, borderRadius: "50%", display: "flex", alignItems: "center", justifyContent: "center", mb: -8 }}
            >
              <AddIcon fontSize="small" color="action" />
            </Paper>
          </Stack>

          <Typography variant="h5" color="text.secondary" sx={{ maxWidth: 340, fontWeight: 500 }}>
            Turn Dadi’s{" "}
            <Box component="span" sx={{ color: "secondary.main", fontWeight: 700 }}>
              kitchen clips
            </Box>{" "}
            into a timeless family recipe
          </Typography>

          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: "wrap", justifyContent: "center", mt: 4 }}>
            {SUGGESTIONS.map((s) => (
              <Chip
                key={s}
                label={s}
                onClick={() => setTitle(s)}
                sx={{
                  bgcolor: "#fffdf8",
                  border: "1px solid rgba(120, 74, 38, 0.14)",
                  "&:hover": { bgcolor: "#fef3c7" },
                }}
              />
            ))}
          </Stack>
        </Stack>
      ) : (
        <Card>
          <CardContent sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
              <Box>
                <Typography variant="h6" sx={{ fontWeight: 700 }}>
                  {title || "Untitled Recipe"}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  Draft ID: {recipeId}
                </Typography>
              </Box>
              <Chip label={`${clips.length} clip(s)`} size="small" />
            </Stack>

            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 4, bgcolor: "#faf6ee", borderColor: "rgba(120, 74, 38, 0.14)" }}>
              <FormControlLabel
                control={
                  <Checkbox
                    checked={consentAccepted}
                    onChange={(e) => setConsentAccepted(e.target.checked)}
                    size="small"
                  />
                }
                label={
                  <Box>
                    <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
                      <VerifiedUserIcon color="success" sx={{ fontSize: 15 }} />
                      <Typography variant="caption" sx={{ fontWeight: 700 }}>
                        Third-Party AI Processing Consent (Required)
                      </Typography>
                    </Stack>
                    <Typography variant="caption" color="text.secondary" sx={{ display: "block" }}>
                      I consent to private video & audio processing by third-party AI APIs (Sarvam
                      AI, Groq, Gemini/OpenRouter). Pan check photos auto-delete after 7 days.
                    </Typography>
                  </Box>
                }
              />
            </Paper>

            <Button
              component="label"
              variant="outlined"
              disabled={busy}
              sx={{
                py: 3.5,
                borderStyle: "dashed",
                borderWidth: 2,
                borderColor: "#d6b89c",
                borderRadius: 4,
                flexDirection: "column",
                gap: 0.75,
                bgcolor: "#f7f0e4",
                color: "text.primary",
              }}
            >
              <CloudUploadIcon sx={{ fontSize: 30 }} />
              <Typography variant="body2" sx={{ fontWeight: 600 }}>
                Select Video Clip #{clips.length + 1} (.mp4, .mov, .webm)
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Up to 5 min / 200 MB • Direct private S3 upload
              </Typography>
              <input
                type="file"
                accept="video/mp4,video/quicktime,video/webm"
                hidden
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleUploadClip(f);
                }}
              />
            </Button>

            {clips.length > 0 && (
              <Paper
                variant="outlined"
                sx={{ borderRadius: 4, bgcolor: "#ffffff", borderColor: "rgba(0,0,0,0.06)", overflow: "hidden" }}
              >
                {clips.map((c, idx) => {
                  const isBusy = ["uploading", "uploaded", "transcribing", "analyzing"].includes(c.status);
                  return (
                    <Box key={c.jobId}>
                      {idx > 0 && <Divider />}
                      <Stack
                        direction="row"
                        spacing={1.5}
                        sx={{ px: 2, py: 1.5, justifyContent: "space-between", alignItems: "center" }}
                      >
                        <Typography variant="body2" noWrap sx={{ pr: 1, fontWeight: 500 }}>
                          <strong>Clip {c.clipIndex}:</strong> {c.fileName}
                        </Typography>
                        <Chip
                          size="small"
                          icon={isBusy ? <CircularProgress size={12} /> : <CheckCircleIcon sx={{ fontSize: "14px !important" }} />}
                          label={c.status.replace("_", " ")}
                          sx={{
                            height: 24,
                            fontSize: 11,
                            textTransform: "capitalize",
                            flexShrink: 0,
                            bgcolor: isBusy ? "#fef3c7" : "#dcfce7",
                            color: isBusy ? "#b45309" : "#15803d",
                          }}
                        />
                      </Stack>
                    </Box>
                  );
                })}
              </Paper>
            )}

            <Button
              variant="contained"
              color="success"
              fullWidth
              size="large"
              disabled={!allReady || busy}
              onClick={handleFinalize}
              sx={{ py: 1.4 }}
            >
              Finish Recipe & Open Cook-Along
            </Button>
          </CardContent>
        </Card>
      )}

      {!recipeId && (
        <Box
          sx={{
            position: "fixed",
            bottom: 20,
            left: 0,
            right: 0,
            zIndex: 30,
            mx: "auto",
            maxWidth: 460,
            px: 1.5,
          }}
        >
          <Paper
            component="form"
            onSubmit={handleCreateDraft}
            elevation={6}
            sx={{
              p: 1.5,
              borderRadius: 7,
              bgcolor: "#fffdf8",
              border: "1px solid rgba(120, 74, 38, 0.16)",
            }}
          >
            <InputBase
              fullWidth
              required
              placeholder="Name the dish (e.g., Dadi's Gajar Ka Halwa)..."
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              sx={{ px: 1, pb: 1.25, pt: 0.5, fontSize: 14 }}
            />
            <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
              <Select
                size="small"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                sx={{ borderRadius: 999, bgcolor: "#f5f5f4", fontSize: 12, fontWeight: 600, "& fieldset": { border: 0 } }}
              >
                <MenuItem value="hinglish">Hinglish</MenuItem>
                <MenuItem value="hindi">Hindi</MenuItem>
                <MenuItem value="english">English</MenuItem>
              </Select>
              <IconButton
                type="submit"
                disabled={busy}
                aria-label="Create draft recipe"
                sx={{ bgcolor: "#111111", color: "#ffffff", width: 36, height: 36, "&:hover": { bgcolor: "#292524" } }}
              >
                {busy ? <CircularProgress size={16} color="inherit" /> : <ArrowUpwardIcon fontSize="small" />}
              </IconButton>
            </Stack>
          </Paper>
        </Box>
      )}
    </Container>
  );
}

export default function UploadPage() {
  return (
    <Suspense fallback={<Container maxWidth="sm" sx={{ py: 8, textAlign: "center" }}><CircularProgress /></Container>}>
      <UploadContent />
    </Suspense>
  );
}
