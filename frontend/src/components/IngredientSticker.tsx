"use client";

import { useState } from "react";
import { Box, Chip, Paper, Tooltip, Typography } from "@mui/material";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";

interface IngredientStickerProps {
  name: string;
  quantity?: string;
  isVague?: boolean;
  optional?: boolean;
  tilt?: "left" | "right" | "none";
  compact?: boolean;
}

const FOOD_EMOJI_MAP: Array<[string, string]> = [
  ["carrot", "🥕"],
  ["gajar", "🥕"],
  ["ghee", "🧈"],
  ["butter", "🧈"],
  ["milk", "🥛"],
  ["egg", "🥚"],
  ["sugar", "🍯"],
  ["salt", "🧂"],
  ["chili", "🌶️"],
  ["chilli", "🌶️"],
  ["pepper", "🫑"],
  ["capsicum", "🫑"],
  ["onion", "🧅"],
  ["garlic", "🧄"],
  ["ginger", "🫚"],
  ["tomato", "🍅"],
  ["ketchup", "🍅"],
  ["cucumber", "🥒"],
  ["lettuce", "🥬"],
  ["spinach", "🥬"],
  ["cabbage", "🥬"],
  ["coriander", "🌿"],
  ["curry", "🌿"],
  ["paneer", "🧀"],
  ["cheese", "🧀"],
  ["flour", "🌾"],
  ["wheat", "🌾"],
  ["semolina", "🌾"],
  ["cornflour", "🥣"],
  ["oil", "🫒"],
  ["vinegar", "🍾"],
  ["soy", "🥢"],
  ["almond", "🌰"],
  ["cashew", "🥜"],
  ["pistachio", "🥜"],
  ["makhana", "⚪"],
  ["fox nut", "⚪"],
  ["cardamom", "🫛"],
  ["saffron", "🌺"],
  ["water", "💧"],
  ["potato", "🥔"],
];

export function getFoodEmoji(name: string): string {
  const low = name.toLowerCase();
  for (const [key, emoji] of FOOD_EMOJI_MAP) {
    if (low.includes(key)) return emoji;
  }
  return "🥘";
}

function splitQuantityNote(raw?: string): { shortQty: string; note: string | null } {
  if (!raw) return { shortQty: "", note: null };
  const match = raw.match(/^([^(]+?)\s*\(([^)]+)\)\s*$/);
  if (match) {
    return { shortQty: match[1].trim(), note: match[2].trim() };
  }
  return { shortQty: raw, note: null };
}

export function IngredientSticker({
  name,
  quantity,
  isVague,
  optional,
  tilt = "none",
  compact = false,
}: IngredientStickerProps) {
  const [openNote, setOpenNote] = useState(false);
  const emoji = getFoodEmoji(name);
  const rotateDeg = tilt === "left" ? "-3deg" : tilt === "right" ? "3deg" : "0deg";
  const { shortQty, note } = splitQuantityNote(quantity);

  return (
    <Box
      sx={{
        position: "relative",
        display: "flex",
        flexShrink: 0,
        flexDirection: "column",
        alignItems: "center",
        textAlign: "center",
        width: compact ? "auto" : 116,
      }}
    >
      <Tooltip title={note ?? name} arrow>
        <Paper
          onClick={() => note && setOpenNote((v) => !v)}
          elevation={0}
          sx={{
            position: "relative",
            width: compact ? 48 : 64,
            height: compact ? 48 : 64,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            borderRadius: 4,
            bgcolor: "#fffdf8",
            border: "3px solid #fffdf8",
            outline: "1px solid rgba(194, 89, 52, 0.16)",
            boxShadow: "0 8px 20px rgba(42, 30, 23, 0.08)",
            fontSize: compact ? 24 : 30,
            transform: `rotate(${rotateDeg})`,
            cursor: note ? "pointer" : "default",
            transition: "transform 0.15s ease",
            "&:hover": { transform: `rotate(${rotateDeg}) scale(1.06)` },
          }}
        >
          <span aria-hidden="true">{emoji}</span>
          {optional && !compact && (
            <Chip
              label="opt"
              size="small"
              sx={{
                position: "absolute",
                top: -10,
                right: -12,
                height: 18,
                fontSize: 9,
                bgcolor: "#ffedd5",
                color: "#9a3412",
                border: "1px solid rgba(194, 89, 52, 0.25)",
                "& .MuiChip-label": { px: 0.75 },
              }}
            />
          )}
        </Paper>
      </Tooltip>

      {!compact && (
        <Box sx={{ mt: 1, width: "100%", px: 0.5 }}>
          <Typography
            variant="caption"
            sx={{
              display: "-webkit-box",
              WebkitLineClamp: 2,
              WebkitBoxOrient: "vertical",
              overflow: "hidden",
              fontWeight: 600,
              lineHeight: 1.25,
              color: "text.primary",
            }}
          >
            {name}
          </Typography>
          {shortQty && (
            <Typography
              variant="caption"
              sx={{
                display: "inline-flex",
                alignItems: "center",
                gap: 0.3,
                mt: 0.25,
                fontSize: 11,
                color: "text.secondary",
              }}
            >
              {isVague ? `~${shortQty}` : shortQty}
              {note && <InfoOutlinedIcon sx={{ fontSize: 12 }} />}
            </Typography>
          )}
          {openNote && note && (
            <Paper
              elevation={2}
              sx={{
                mt: 0.5,
                px: 1,
                py: 0.5,
                bgcolor: "#2a1e17",
                color: "#fffdf8",
                fontSize: 10,
                borderRadius: 2,
              }}
            >
              {note}
            </Paper>
          )}
        </Box>
      )}
    </Box>
  );
}
