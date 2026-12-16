# Inside the Golden Age

*Look closer, then paint it yourself.*

## Overview

Inside the Golden Age is an interactive website that analyses Dutch 17th-century paintings. Each painting can be explored through five lenses: colour, depth, attention, lines and layers. The results form the basis of a step-by-step tutorial for recreating the painting by hand.

The project is intended for anyone interested in painting. No knowledge of art history or computer vision is required.

**Status:** preliminary version. The five lenses are complete for 49 paintings. The painting tutorial is a prototype.

## Running the website

[Python](https://www.python.org/downloads/) is the only requirement. All analysis results are included.

**Windows:** double-click `website_preview/start_website.bat`.

**Any system:** run the following command in the project folder, then open <http://localhost:8765>.

```
python -m http.server 8765 --directory website_preview
```

Opening `index.html` directly is not supported, because browsers then block the colour analysis.

## Analysis and models

| Lens | Result | Method |
|---|---|---|
| **Colour** | Ten main colours and where they appear | [Okolors](https://github.com/Ivordir/Okolors) (colour clustering) |
| **Depth** | Estimated distance: dark is near, light is far | [Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) |
| **Attention** | Areas where viewers are predicted to look | [DeepGaze IIE](https://github.com/matthias-k/DeepGaze) |
| **Lines** | The painting as a line drawing | Lineart detector from [controlnet_aux](https://github.com/huggingface/controlnet_aux) |
| **Layers** | The painting reduced to a few flat colours | Calculated in the browser from the main colours |

Depth, Attention and Lines use existing pre-trained models.

### In development

Models for three further types of analysis are currently being trained:

- **Light**
- **Composition**
- **Shapes**

They are not yet part of the website.

## Repository contents

| Path | Contents |
|---|---|
| `website_preview/` | The website, including images and analysis results |
| `*.py` | Scripts for collecting and analysing the paintings |
| `manifest.csv` | List of all collected paintings |
| `requirements.txt` | Python packages for the analysis scripts; not needed for the website |

The original images are not included because of their size. Depth Anything 3 and Okolors must be installed separately to run the analysis scripts.

## Limitations

- The results are automatic estimates, not art-historical facts. The models were not designed specifically for paintings.
- Only the sketch step of the tutorial currently has a demonstration.
- Visitors cannot yet add their own paintings.

## Credits

**Images:** Rijksmuseum, The Metropolitan Museum of Art, Art Institute of Chicago and Wikimedia Commons.

**Fonts:** Besley and Inter, from Google Fonts.

**AI assistance:** Claude Code, Depth Anything 3, DeepGaze IIE, Lineart (controlnet_aux). Additional tools: OpenCode, Ollama.
