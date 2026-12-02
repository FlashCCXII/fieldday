// Rasterise the logo mark into the PNG icons browsers and phones ask for.
//
// public/brand/mark.svg is the single source of truth for the logo. Edit that,
// then run `npm run icons` - never hand-edit the PNGs, or they drift from the
// SVG the app itself renders.
import sharp from "sharp";
import { readFileSync, writeFileSync } from "node:fs";

const mark = readFileSync("public/brand/mark.svg");
const maskable = readFileSync("public/brand/mark-maskable.svg");

const outputs = [
  // [source, size, file]
  [mark, 32, "public/favicon-32.png"],
  [maskable, 180, "public/apple-touch-icon.png"], // iOS rounds the corners itself
  [mark, 192, "public/brand/icon-192.png"],
  [mark, 512, "public/brand/icon-512.png"],
  [maskable, 512, "public/brand/icon-maskable-512.png"],
];

for (const [src, size, file] of outputs) {
  await sharp(src, { density: Math.ceil((72 * size) / 32) })
    .resize(size, size)
    .png({ compressionLevel: 9 })
    .toFile(file);
  console.log(`  ${file} (${size}x${size})`);
}

writeFileSync(
  "public/manifest.webmanifest",
  JSON.stringify(
    {
      name: "Field Day Plays",
      short_name: "Field Day",
      description: "Prop projections, probabilities and pick tracking across every major sport.",
      start_url: "/",
      display: "standalone",
      // The Sheet's page colour (DESIGN.md), behind the Ink mark.
      background_color: "#F6F6F3",
      theme_color: "#F6F6F3",
      icons: [
        { src: "/brand/icon-192.png", sizes: "192x192", type: "image/png" },
        { src: "/brand/icon-512.png", sizes: "512x512", type: "image/png" },
        { src: "/brand/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
      ],
    },
    null,
    2
  ) + "\n"
);
console.log("  public/manifest.webmanifest");
