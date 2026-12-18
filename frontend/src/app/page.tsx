"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Box,
  Button,
  Card,
  CardActionArea,
  CardContent,
  Chip,
  Container,
  Divider,
  IconButton,
  InputBase,
  Paper,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import AccessTimeIcon from "@mui/icons-material/AccessTime";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import LocalDiningIcon from "@mui/icons-material/LocalDining";
import LogoutIcon from "@mui/icons-material/Logout";
import RefreshIcon from "@mui/icons-material/Refresh";
import RestaurantIcon from "@mui/icons-material/Restaurant";
import UploadFileIcon from "@mui/icons-material/UploadFile";
import { IngredientSticker } from "@/components/IngredientSticker";
import { DEMO_RECIPE } from "@/lib/demoRecipe";
import { getSupabaseClient } from "@/lib/supabase";

interface RecipeRow {
  id: string;
  title: string;
  language: string;
  status: string;
  clip_count: number;
  updated_at: string;
}

export default function CookbookDashboard() {
  const router = useRouter();
  const [recipes, setRecipes] = useState<RecipeRow[]>([]);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [emailInput, setEmailInput] = useState("");
  const [authMsg, setAuthMsg] = useState("");
  const [filter, setFilter] = useState<"all" | "ready" | "draft">("all");
  const [quickTitle, setQuickTitle] = useState("");

  const supabase = getSupabaseClient();

  useEffect(() => {
    if (!supabase) return;
    supabase.auth.getUser().then(({ data }) => {
      setUserEmail(data.user?.email ?? null);
    });
    supabase
      .from("recipes")
      .select("id,title,language,status,clip_count,updated_at")
      .order("updated_at", { ascending: false })
      .then(({ data }) => {
        if (data) setRecipes(data as RecipeRow[]);
      });
  }, [supabase]);

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase || !emailInput.trim()) return;
    const { error } = await supabase.auth.signInWithOtp({ email: emailInput.trim() });
    setAuthMsg(error ? error.message : "Magic link sent! Check your inbox.");
  };

  const handleSignOut = async () => {
    if (!supabase) return;
    await supabase.auth.signOut();
    setUserEmail(null);
  };

  const filteredRecipes = recipes.filter((r) => {
    if (filter === "all") return true;
    if (filter === "ready") return r.status === "ready";
    return r.status !== "ready";
  });

  const goUpload = () => {
    const q = quickTitle.trim() ? `?title=${encodeURIComponent(quickTitle.trim())}` : "";
    router.push(`/upload${q}`);
  };

  return (
    <Container maxWidth={false} sx={{ maxWidth: 460, mx: "auto", minHeight: "100vh", px: 2, pt: 2.5, pb: 18 }}>
      {/* Top Bar */}
      <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: 4 }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
          <Paper
            elevation={0}
            sx={{
              width: 42,
              height: 42,
              borderRadius: "50%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              bgcolor: "#fef3c7",
              color: "#b45309",
              border: "1px solid rgba(217, 119, 6, 0.25)",
            }}
          >
            <LocalDiningIcon fontSize="small" />
          </Paper>
          <Box>
            <Typography variant="body2" sx={{ fontWeight: 700, lineHeight: 1.1 }}>
              Dadi Ka Nuskha
            </Typography>
            <Typography variant="caption" color="secondary.main" sx={{ fontWeight: 600, fontSize: 11 }}>
              घर की रसोई • Family Rasoi
            </Typography>
          </Box>
        </Stack>

        <Stack direction="row" spacing={1}>
          {userEmail && (
            <IconButton
              onClick={handleSignOut}
              title="Sign out"
              sx={{ bgcolor: "#fffdf8", border: "1px solid rgba(120, 74, 38, 0.14)" }}
            >
              <LogoutIcon fontSize="small" />
            </IconButton>
          )}
          <IconButton
            onClick={() => window.location.reload()}
            title="Refresh cookbook"
            sx={{ bgcolor: "#fffdf8", border: "1px solid rgba(120, 74, 38, 0.14)" }}
          >
            <RefreshIcon fontSize="small" />
          </IconButton>
        </Stack>
      </Stack>

      {/* Two-Tone Editorial Header */}
      <Box sx={{ mb: 3 }}>
        <Typography variant="h4" sx={{ fontWeight: 700, letterSpacing: "-0.02em", lineHeight: 1.15 }}>
          Your family’s rasoi.
        </Typography>
        <Typography variant="h4" color="secondary.main" sx={{ fontWeight: 600, letterSpacing: "-0.02em" }}>
          Preserved with pyaar
        </Typography>

        <ToggleButtonGroup
          value={filter}
          exclusive
          onChange={(_, val) => val && setFilter(val)}
          size="small"
          sx={{
            mt: 2.5,
            bgcolor: "#efe7da",
            p: 0.5,
            borderRadius: 999,
            "& .MuiToggleButton-root": {
              border: 0,
              borderRadius: "999px !important",
              px: 2,
              py: 0.6,
              textTransform: "none",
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
          <ToggleButton value="all">All Nuskhe</ToggleButton>
          <ToggleButton value="ready">Ready</ToggleButton>
          <ToggleButton value="draft">Drafts</ToggleButton>
        </ToggleButtonGroup>
      </Box>

      {/* Supabase Auth Card */}
      {supabase && !userEmail && (
        <Card sx={{ mb: 2.5 }}>
          <CardContent>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 1.5 }}>
              Sign in to sync your family cookbook
            </Typography>
            <Stack component="form" onSubmit={handleSignIn} direction={{ xs: "column", sm: "row" }} spacing={1}>
              <TextField
                type="email"
                size="small"
                fullWidth
                placeholder="you@example.com"
                value={emailInput}
                onChange={(e) => setEmailInput(e.target.value)}
                sx={{ "& .MuiOutlinedInput-root": { borderRadius: 999, bgcolor: "#faf6ee" } }}
              />
              <Button type="submit" variant="contained" sx={{ px: 3, whiteSpace: "nowrap" }}>
                Send Link
              </Button>
            </Stack>
            {authMsg && (
              <Typography variant="caption" color="secondary.dark" sx={{ display: "block", mt: 1 }}>
                {authMsg}
              </Typography>
            )}
          </CardContent>
        </Card>
      )}

      {/* Cookbook Cards */}
      <Stack spacing={2}>
        {(filter === "all" || filter === "ready") && (
          <Card>
            <CardActionArea component={Link} href={`/cook-along/${DEMO_RECIPE.recipe_id}`} sx={{ p: 2.5 }}>
              <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: 2 }}>
                <Chip
                  icon={<AccessTimeIcon sx={{ fontSize: "14px !important" }} />}
                  label={`Nuskha #1 • ${DEMO_RECIPE.clip_count} clips`}
                  size="small"
                  sx={{ bgcolor: "#fef3c7", color: "#b45309", fontSize: 11, height: 24 }}
                />
                <Stack direction="row" spacing={0.5} sx={{ alignItems: "center", color: "text.secondary" }}>
                  <RestaurantIcon sx={{ fontSize: 14 }} />
                  <Typography variant="caption">{DEMO_RECIPE.ingredients?.length ?? 5} ingredients</Typography>
                </Stack>
              </Stack>

              {/* Masala Dabba Sticker Row */}
              <Stack direction="row" spacing={1.5} sx={{ justifyContent: "center", mb: 2.25 }}>
                {(DEMO_RECIPE.ingredients ?? []).slice(0, 4).map((ing, i) => (
                  <IngredientSticker
                    key={ing.name}
                    name={ing.name}
                    tilt={i % 2 === 0 ? "left" : "right"}
                    compact
                  />
                ))}
              </Stack>

              <Divider sx={{ borderStyle: "dashed", mb: 1.75 }} />

              <Box sx={{ textAlign: "center" }}>
                <Typography variant="h6" sx={{ fontWeight: 700 }}>
                  {DEMO_RECIPE.title}
                </Typography>
                <Typography className="font-dadi-note" variant="body2" color="secondary.main" sx={{ mt: 0.25 }}>
                  Hinglish family recipe • {DEMO_RECIPE.steps.length} visual steps
                </Typography>
              </Box>
            </CardActionArea>
          </Card>
        )}

        {filteredRecipes.map((r) => (
          <Card key={r.id}>
            <CardActionArea
              component={Link}
              href={r.status === "ready" ? `/cook-along/${r.id}` : `/upload?recipeId=${r.id}`}
              sx={{ p: 2.5 }}
            >
              <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: 1.5 }}>
                <Chip
                  label={r.status}
                  size="small"
                  sx={{
                    textTransform: "capitalize",
                    height: 22,
                    fontSize: 11,
                    bgcolor: r.status === "ready" ? "#dcfce7" : "#ffedd5",
                    color: r.status === "ready" ? "#15803d" : "#9a3412",
                  }}
                />
                <Typography variant="caption" color="text.secondary">
                  {r.clip_count} clip(s)
                </Typography>
              </Stack>
              <Box sx={{ textAlign: "center" }}>
                <Typography variant="h6" sx={{ fontWeight: 700 }}>
                  {r.title}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  {r.language || "hinglish"} • Tap to {r.status === "ready" ? "cook along" : "resume"}
                </Typography>
              </Box>
            </CardActionArea>
          </Card>
        ))}
      </Stack>

      {/* Bottom Floating Rasoi Dock */}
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
          elevation={6}
          sx={{
            p: 1.5,
            borderRadius: 7,
            bgcolor: "#fffdf8",
            border: "1px solid rgba(120, 74, 38, 0.16)",
            boxShadow: "0 12px 32px rgba(42, 30, 23, 0.12)",
          }}
        >
          <InputBase
            fullWidth
            placeholder="Name a family dish to preserve (e.g., Dadi's Kheer)..."
            value={quickTitle}
            onChange={(e) => setQuickTitle(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") goUpload();
            }}
            sx={{ px: 1, pb: 1.25, pt: 0.5, fontSize: 14 }}
          />
          <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
            <Button
              component={Link}
              href="/upload"
              size="small"
              startIcon={<UploadFileIcon fontSize="small" />}
              sx={{ bgcolor: "#f5efe6", color: "text.primary", px: 2 }}
            >
              Upload Video
            </Button>
            <IconButton
              onClick={goUpload}
              title="Start new recipe"
              sx={{
                bgcolor: "#c25934",
                color: "#fffdf8",
                width: 36,
                height: 36,
                "&:hover": { bgcolor: "#9a3412" },
              }}
            >
              <ArrowUpwardIcon fontSize="small" />
            </IconButton>
          </Stack>
        </Paper>
      </Box>
    </Container>
  );
}
