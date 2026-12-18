"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  Box,
  Button,
  CircularProgress,
  Container,
  IconButton,
  Paper,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import CameraAltIcon from "@mui/icons-material/CameraAlt";
import { CheckWithDadiModal } from "@/components/CheckWithDadiModal";
import { DualPanePlayer } from "@/components/DualPanePlayer";
import { IngredientSticker } from "@/components/IngredientSticker";
import { VoiceController } from "@/components/VoiceController";
import { getRecipe, saveStepOverride } from "@/lib/api";
import { DEMO_RECIPE } from "@/lib/demoRecipe";
import type { RecipeDetail } from "@/lib/types";

export default function CookAlongPage() {
  const params = useParams<{ recipeId: string }>();
  const recipeId = params.recipeId;

  const [recipe, setRecipe] = useState<RecipeDetail | null>(null);
  const [activeIdx, setActiveIdx] = useState(0);
  const [checkOpen, setCheckOpen] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      if (recipeId === DEMO_RECIPE.recipe_id || !process.env.NEXT_PUBLIC_API_RECIPES_URL) {
        setRecipe(DEMO_RECIPE);
        setLoading(false);
        return;
      }
      try {
        const data = await getRecipe(recipeId);
        if (!cancelled) setRecipe(data);
      } catch {
        if (!cancelled) setRecipe(DEMO_RECIPE);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [recipeId]);

  const speak = useCallback((text: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = "en-IN";
    window.speechSynthesis.speak(utter);
  }, []);

  const activeStep = recipe?.steps[activeIdx];

  const handleRepeat = useCallback(() => {
    if (!activeStep) return;
    speak(activeStep.user_override?.custom_action || activeStep.translated_action);
  }, [activeStep, speak]);

  const handleSaveOverride = async (stepNumber: number, customAction: string, customNote: string) => {
    if (!recipe) return;
    if (recipe.recipe_id !== DEMO_RECIPE.recipe_id && process.env.NEXT_PUBLIC_API_OVERRIDE_URL) {
      await saveStepOverride({
        recipe_id: recipe.recipe_id,
        step_number: stepNumber,
        custom_action: customAction,
        custom_note: customNote,
      });
    }
    setRecipe((prev) =>
      prev
        ? {
            ...prev,
            steps: prev.steps.map((s) =>
              s.step_number === stepNumber
                ? { ...s, user_override: { custom_action: customAction, custom_note: customNote } }
                : s
            ),
          }
        : prev
    );
  };

  if (loading) {
    return (
      <Stack sx={{ minHeight: "100vh", justifyContent: "center", alignItems: "center" }} direction="row" spacing={1.5}>
        <CircularProgress size={20} />
        <Typography variant="body2" color="text.secondary">
          Loading recipe...
        </Typography>
      </Stack>
    );
  }

  if (!recipe || !activeStep) {
    return (
      <Container maxWidth="sm" sx={{ py: 10, textAlign: "center" }}>
        <Typography sx={{ mb: 2 }}>No steps found for this recipe.</Typography>
        <Button component={Link} href="/" variant="contained">
          Return to Cookbook
        </Button>
      </Container>
    );
  }

  return (
    <Container maxWidth={false} sx={{ maxWidth: 460, mx: "auto", px: 2, pt: 2, pb: 14 }}>
      <Stack spacing={2}>
        {/* Top Bar */}
        <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
          <IconButton
            component={Link}
            href="/"
            sx={{ bgcolor: "#fffdf8", border: "1px solid rgba(120, 74, 38, 0.14)" }}
          >
            <ArrowBackIcon fontSize="small" />
          </IconButton>
          <Button
            variant="outlined"
            size="small"
            startIcon={<CameraAltIcon fontSize="small" />}
            onClick={() => setCheckOpen(true)}
            sx={{ bgcolor: "#fffdf8", borderColor: "rgba(120, 74, 38, 0.18)", color: "text.primary", px: 2 }}
          >
            Check with Dadi
          </Button>
        </Stack>

        {/* Two-Tone Hero + Aligned Sticker Dish Thumbnail */}
        <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "flex-start", gap: 2 }}>
          <Box>
            <Typography variant="subtitle1" color="secondary.main" sx={{ fontWeight: 600 }}>
              Step {activeStep.step_number} of {recipe.steps.length}
            </Typography>
            <Typography variant="h4" sx={{ fontWeight: 700, letterSpacing: "-0.02em" }}>
              {recipe.title}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              Follow each visual benchmark or tap Check with Dadi to verify your pan.
            </Typography>
          </Box>

          <Paper
            elevation={0}
            sx={{
              display: "flex",
              width: 68,
              height: 68,
              flexShrink: 0,
              borderRadius: 3.5,
              overflow: "hidden",
              border: "3px solid #fffdf8",
              boxShadow: "0 6px 18px rgba(42, 30, 23, 0.10)",
              transform: "rotate(3deg)",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {activeStep.reference_frame_url && !activeStep.reference_frame_url.startsWith("s3://") ? (
              <Box
                component="img"
                src={activeStep.reference_frame_url}
                alt={recipe.title}
                sx={{ width: "100%", height: "100%", objectFit: "cover" }}
              />
            ) : (
              <span style={{ fontSize: 32 }}>🍲</span>
            )}
          </Paper>
        </Stack>

        {/* Ingredient Sticker Strip */}
        {recipe.ingredients && recipe.ingredients.length > 0 && (
          <Stack direction="row" spacing={1} sx={{ overflowX: "auto", pb: 0.5, pt: 1 }}>
            {recipe.ingredients.map((ing, idx) => (
              <IngredientSticker
                key={ing.name}
                name={ing.name}
                quantity={ing.quantity}
                isVague={ing.is_vague}
                optional={ing.optional}
                tilt={idx % 2 === 0 ? "left" : "right"}
              />
            ))}
          </Stack>
        )}

        {/* Segmented Step Track */}
        <Box>
          <ToggleButtonGroup
            value={activeIdx}
            exclusive
            onChange={(_, val) => typeof val === "number" && setActiveIdx(val)}
            size="small"
            sx={{
              bgcolor: "#efe7da",
              p: 0.5,
              borderRadius: 999,
              flexWrap: "wrap",
              "& .MuiToggleButton-root": {
                border: 0,
                borderRadius: "999px !important",
                px: 2,
                py: 0.6,
                textTransform: "capitalize",
                fontSize: 12,
                fontWeight: 600,
                color: "text.secondary",
                "&.Mui-selected": {
                  bgcolor: "#fffdf8",
                  color: "text.primary",
                  boxShadow: "0 1px 4px rgba(42, 30, 23, 0.10)",
                  "&:hover": { bgcolor: "#fffdf8" },
                },
              },
            }}
          >
            {recipe.steps.map((s, idx) => (
              <ToggleButton key={s.step_number} value={idx}>
                {s.step_number}. {s.phase}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Box>

        <DualPanePlayer
          step={activeStep}
          ingredients={recipe.ingredients}
          onSaveOverride={handleSaveOverride}
          onOpenCheckPan={() => setCheckOpen(true)}
        />

        <Box
          sx={{
            position: "fixed",
            bottom: 12,
            left: 0,
            right: 0,
            zIndex: 30,
            mx: "auto",
            maxWidth: 460,
            px: 1.5,
          }}
        >
          <VoiceController
            canPrev={activeIdx > 0}
            canNext={activeIdx < recipe.steps.length - 1}
            onPrev={() => setActiveIdx((i) => Math.max(0, i - 1))}
            onNext={() => setActiveIdx((i) => Math.min(recipe.steps.length - 1, i + 1))}
            onRepeat={handleRepeat}
            onCheckPan={() => setCheckOpen(true)}
          />
        </Box>
      </Stack>

      <CheckWithDadiModal
        recipeId={recipe.recipe_id}
        step={activeStep}
        open={checkOpen}
        onClose={() => setCheckOpen(false)}
        onSpeak={speak}
      />
    </Container>
  );
}
