# Component credits

Samvaad adapts interactions from two open source collections. The implementations in [landingMotion.ts](../apps/web/src/landingMotion.ts), [landingMotion.css](../apps/web/src/landingMotion.css) and [design.css](../apps/web/src/design.css) use studio tokens, GSAP and native browser features.

- [Uiverse Galaxy · dull-dragonfly-5 by vinodjangid07](https://github.com/uiverse-io/galaxy/blob/adbd2adde0a299a3956ea288fb444ec01891ca41/Forms/vinodjangid07_dull-dragonfly-5.html) supplies the dashed drop area, centered cloud, stacked instructions and inset browse control. [ScriptTools](../apps/web/src/ScriptTools.tsx) uses a keyboard-operable button, Lucide icon and hidden file input with local and remote preview paths.
- [Uiverse Galaxy · calm-eel-15 by themrsami](https://github.com/uiverse-io/galaxy/blob/adbd2adde0a299a3956ea288fb444ec01891ca41/Inputs/themrsami_calm-eel-15.html) supplies the rounded search bar, inset round icon and focus glow in [Select](../apps/web/src/Select.tsx). The React listbox and keyboard handling are local. [White-wombat-51 by mRcOol7](https://github.com/uiverse-io/galaxy/blob/adbd2adde0a299a3956ea288fb444ec01891ca41/Inputs/mRcOol7_white-wombat-51.html) supplies the gradient fill and inset shadow for text fields.
- [Magic UI · Magic Card](https://github.com/magicuidesign/magicui/blob/main/apps/www/registry/magicui/magic-card.tsx) supplies the pointer-relative radial overlay for the composer. Samvaad uses CSS properties and skips the effect for touch and reduced motion.

- [Uiverse Galaxy · fast-cat-82 by 0xnihilism](https://github.com/uiverse-io/galaxy/blob/main/Buttons/0xnihilism_fast-cat-82.html) inspired the hard shadow and pressed travel of the primary action. The amber edge moves vertically.
- Magic UI’s [Shimmer Button](https://github.com/magicuidesign/magicui/blob/main/apps/www/registry/magicui/shimmer-button.tsx) and [Border Beam](https://github.com/magicuidesign/magicui/blob/main/apps/www/registry/magicui/border-beam.tsx) informed the clipped button glint and composer edge highlight. Each runs once on interaction.
- Magic UI’s [Blur Fade](https://github.com/magicuidesign/magicui/blob/main/apps/www/registry/magicui/blur-fade.tsx) informed the staggered entrance. Samvaad uses opacity and a short vertical offset without a blur filter.
- Magic UI’s [Animated Theme Toggler](https://github.com/magicuidesign/magicui/blob/main/apps/www/registry/magicui/animated-theme-toggler.tsx) informed the circular reveal. A React callback controls the theme in memory.

## License notices

[Uiverse Galaxy](https://github.com/uiverse-io/galaxy/blob/main/LICENSE) and [Magic UI](https://github.com/magicuidesign/magicui/blob/main/LICENSE.md) share the following terms.

```
MIT License

Copyright (c) 2023 Uiverse.io
Copyright (c) Magic UI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
