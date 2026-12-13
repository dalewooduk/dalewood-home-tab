// Package icon draws the Dalewood Farm Cameras mark: hills, a Simmental, and a dome camera.
package icon

import (
	"bytes"
	"image"
	"image/color"
	"image/png"
	"math"
)

// SVG is the crisp logo used in the header, the login screen and the favicon.
func SVG() string {
	return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Dalewood Farm Cameras">
  <rect width="64" height="64" rx="14" fill="#143528"/>
  <circle cx="50" cy="14" r="4.2" fill="#e4c27a"/>
  <ellipse cx="22" cy="50" rx="24" ry="12" fill="#1d5c3c"/>
  <ellipse cx="44" cy="54" rx="22" ry="10" fill="#2f7a4a"/>
  <ellipse cx="28" cy="46" rx="11" ry="6" fill="#8c3a32"/>
  <ellipse cx="22" cy="44.5" rx="3.4" ry="2.2" fill="#f3efe4"/>
  <circle cx="18.2" cy="43.2" r="3.5" fill="#f3efe4"/>
  <circle cx="17.2" cy="43.1" r="0.55" fill="#143528"/>
  <path d="M16.2 40.4c-.2-1.6.8-2.4 1.5-1.2" fill="none" stroke="#f4f1ea" stroke-width="1.15" stroke-linecap="round"/>
  <path d="M19.2 40.1c.2-1.6 1.3-2.2 1.7-.8" fill="none" stroke="#f4f1ea" stroke-width="1.15" stroke-linecap="round"/>
  <rect x="46.4" y="36.5" width="1.8" height="8" rx="0.8" fill="#f4f1ea"/>
  <rect x="42.4" y="34.6" width="9.6" height="3.6" rx="1.2" fill="#f4f1ea"/>
  <path d="M43.6 34.6a4.8 3.6 0 0 1 7.2 0z" fill="#f7f4ee"/>
  <circle cx="47.2" cy="33.2" r="1.35" fill="#1c2420"/>
  <circle cx="47.6" cy="32.8" r="0.4" fill="#d7ebe0"/>
</svg>`
}

// PNG renders the same mark at the requested square size.
func PNG(size int) ([]byte, error) {
	if size < 16 {
		size = 16
	}
	img := image.NewRGBA(image.Rect(0, 0, size, size))
	s := float64(size)
	bg := color.RGBA{20, 53, 40, 255}
	for y := 0; y < size; y++ {
		for x := 0; x < size; x++ {
			sd := roundRect(float64(x)+0.5, float64(y)+0.5, s, s, s*0.22)
			if sd < 0.8 {
				a := 1.0
				if sd > -0.8 {
					a = clamp01(0.5 - sd)
				}
				blend(img, x, y, bg, a)
			}
		}
	}
	fillCircle(img, 0.75*s, 0.23*s, 0.078*s, color.RGBA{228, 194, 122, 255})
	fillEllipse(img, 0.34*s, 0.78*s, 0.38*s, 0.18*s, color.RGBA{29, 92, 60, 255})
	fillEllipse(img, 0.68*s, 0.84*s, 0.36*s, 0.16*s, color.RGBA{47, 122, 74, 255})
	fillEllipse(img, 0.44*s, 0.72*s, 0.17*s, 0.09*s, color.RGBA{140, 58, 50, 255})
	fillCircle(img, 0.29*s, 0.675*s, 0.055*s, color.RGBA{243, 239, 228, 255})
	fillCircle(img, 0.275*s, 0.672*s, 0.012*s, color.RGBA{20, 53, 40, 255})
	fillRect(img, 0.725*s, 0.56*s, 0.028*s, 0.14*s, color.RGBA{244, 241, 234, 255})
	fillEllipse(img, 0.74*s, 0.55*s, 0.075*s, 0.045*s, color.RGBA{244, 241, 234, 255})
	fillCircle(img, 0.74*s, 0.50*s, 0.055*s, color.RGBA{247, 244, 238, 255})
	fillRect(img, 0.68*s, 0.52*s, 0.12*s, 0.06*s, color.RGBA{244, 241, 234, 255})
	fillCircle(img, 0.74*s, 0.505*s, 0.018*s, color.RGBA{28, 36, 32, 255})
	var buf bytes.Buffer
	if err := png.Encode(&buf, img); err != nil {
		return nil, err
	}
	return buf.Bytes(), nil
}

func roundRect(x, y, w, h, r float64) float64 {
	qx := math.Abs(x-w/2) - (w/2 - r)
	qy := math.Abs(y-h/2) - (h/2 - r)
	return math.Hypot(math.Max(qx, 0), math.Max(qy, 0)) + math.Min(math.Max(qx, qy), 0) - r
}

func fillCircle(img *image.RGBA, cx, cy, r float64, c color.RGBA) {
	fillEllipse(img, cx, cy, r, r, c)
}

func fillEllipse(img *image.RGBA, cx, cy, rx, ry float64, c color.RGBA) {
	if rx < 0.5 || ry < 0.5 {
		return
	}
	b := img.Bounds()
	minX := int(math.Max(0, math.Floor(cx-rx-1)))
	maxX := int(math.Min(float64(b.Max.X-1), math.Ceil(cx+rx+1)))
	minY := int(math.Max(0, math.Floor(cy-ry-1)))
	maxY := int(math.Min(float64(b.Max.Y-1), math.Ceil(cy+ry+1)))
	for y := minY; y <= maxY; y++ {
		for x := minX; x <= maxX; x++ {
			nx := (float64(x) + 0.5 - cx) / rx
			ny := (float64(y) + 0.5 - cy) / ry
			d := math.Hypot(nx, ny)
			sd := (d - 1) * math.Min(rx, ry)
			if sd < 0.8 {
				a := 1.0
				if sd > -0.8 {
					a = clamp01(0.5 - sd/1.6)
				}
				blend(img, x, y, c, a)
			}
		}
	}
}

func fillRect(img *image.RGBA, x, y, w, h float64, c color.RGBA) {
	b := img.Bounds()
	x0 := int(math.Floor(x))
	y0 := int(math.Floor(y))
	x1 := int(math.Ceil(x + w))
	y1 := int(math.Ceil(y + h))
	for yy := y0; yy < y1; yy++ {
		for xx := x0; xx < x1; xx++ {
			if xx < b.Min.X || yy < b.Min.Y || xx >= b.Max.X || yy >= b.Max.Y {
				continue
			}
			blend(img, xx, yy, c, 1)
		}
	}
}

func blend(img *image.RGBA, x, y int, c color.RGBA, a float64) {
	if a <= 0 {
		return
	}
	if a > 1 {
		a = 1
	}
	i := img.PixOffset(x, y)
	dstA := float64(img.Pix[i+3]) / 255
	outA := a + dstA*(1-a)
	if outA == 0 {
		return
	}
	for ch := 0; ch < 3; ch++ {
		var src float64
		switch ch {
		case 0:
			src = float64(c.R)
		case 1:
			src = float64(c.G)
		default:
			src = float64(c.B)
		}
		dst := float64(img.Pix[i+ch])
		img.Pix[i+ch] = uint8((src*a + dst*dstA*(1-a)) / outA)
	}
	img.Pix[i+3] = uint8(outA * 255)
}

func clamp01(v float64) float64 {
	if v < 0 {
		return 0
	}
	if v > 1 {
		return 1
	}
	return v
}
