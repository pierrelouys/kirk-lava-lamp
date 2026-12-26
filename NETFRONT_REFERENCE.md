# The PSP Internet Browser (NetFront): a technical reference

For an AI agent asked to build web pages for the PlayStation Portable. It describes what the
browser built into the PSP system software can do, how it differs from a current browser,
and what is still unknown.

## Contents

1. Sources and how far to trust them
2. The platform: screen, input, display modes, user settings
3. HTML
4. CSS
5. Images and animation
6. Text, fonts, character sets, text entry
7. JavaScript and the DOM
8. Plug-ins (Flash, PSP plug-in, PSP extended plug-in) and Java
9. Internet Radio mode: the same browser with a large extra API
10. Identifying the PSP: User-Agent, custom headers, JavaScript properties
11. Being launched by a game or application
12. Networking: HTTP, cache, cookies, authentication, TLS
13. Downloads, uploads and installing content
14. Memory
15. JavaScript and animation performance
16. Differences from a current browser
17. Open questions

## 1. Sources and how far to trust them

| Tag | Source | What it is worth |
|---|---|---|
| **[Guide]** | Sony Computer Entertainment, *Guidelines for Creating Content for the PSP Internet Browser*, version 5.00 (2008). Page numbers given as p.N | The vendor's own statement. It has typos and a few contradictions, noted where they matter |
| **[Sony code]** | HTML, CSS and JavaScript of Sony's own Internet Radio players (copyright 2007-2010), as archived in <https://github.com/ticky/psp-radio> | Code Sony shipped to run on this browser. It ran in Internet Radio mode (section 9), and the archived copies have a compatibility script added by the archivist |
| **[Device]** | Observations on one PSP-1000 with custom firmware | Real hardware, but one console and few trials |
| **[Firmware]** | Static reading of the decrypted system software 6.60 modules: `LIBWWW.PRX` (HTML, CSS and script engine), `NETFRONT.PRX` (browser core), `htmlviewer_*.prx` (the browser application) | Shows which names and code exist. It is not execution: "has code behind it" does not prove that a feature behaves well |
| **[Third party]** | Blog posts, wikis, other projects | Unverified |
| **[Inference]** | Deduction from the above or from the age of the standards | Test before relying on it |

How to read the guide's appendix: it lists **available HTML elements**, then **unsupported**
attributes, CSS properties and script members. A name that is absent from an unsupported
list is supported according to Sony, but has not necessarily been tried.

The guide was written for system software 5.00. Where it says a feature starts at a given
version, that version is repeated here.

## 2. The platform

### 2.1 Screen and scrolling

- The browser uses the whole 480 x 272 screen [Guide p.10].
- The screen size "is not reduced or enlarged" [Guide p.10].
- **Pages may be larger than the screen. The user can scroll them. No scroll bars are
  displayed** [Guide p.10]. A visitor therefore gets no scroll bar showing that more content
  exists below or to the side. [Inference] If that matters, make it visible in the design.
- The operation menu is drawn on top of the page [Guide p.10].
- The `screen` object reports width 480, height 272, `availWidth` 480, `availHeight` 272,
  `colorDepth` 32, `pixelDepth` 32 [Guide p.28].

### 2.2 Input

- An on-screen pointer is driven by the analog stick, and the Enter button acts as a mouse
  button. The guide states this for Flash content [Guide p.29]; on pages, the pointer was
  seen in use [Device].
- The directional pad reaches Flash as the four cursor keys [Guide p.29].
- Sony's players attach `onmouseover`, `onmouseout`, `onmousedown` and `onmouseup` to
  images wrapped in `<a href="JavaScript:">` to build graphical buttons [Sony code].
- The L and R triggers go back and forward. A launching application can disable this
  (section 11) [Third party: PSP SDK header].
- Text is typed with the on-screen keyboard (section 6.4).

### 2.3 Display modes

The user chooses one of three [Guide p.14]:

| Mode | What the browser does |
|---|---|
| Standard (default) | Shows the page at its own size and layout |
| Just fit | Keeps the layout and fits it to the screen width. Text may get smaller; wrapping may be applied |
| Smart fit | **Rearranges** the layout to fit the screen width. Text may get smaller; wrapping may be applied |

[Device] On one page, Smart fit discarded absolute positioning: elements meant to float over
the page stacked in document order instead. Selecting the normal mode again under
`View > Display Mode` fixed it.

### 2.4 Settings that change what a page can do

| Setting | Values, default first | Effect | Source |
|---|---|---|---|
| JavaScript | On, Off | Scripts do not run | Guide p.51 |
| Image display | On, Off | A placeholder mark occupies the image's space | Guide p.14 |
| Animation display | On, Off | Animated images show only their first frame | Guide p.14 |
| Character size | Standard, Small, Large | Changes how font sizes map (section 6) | Guide p.11 |
| Display mode | Standard, Just fit, Smart fit | Section 2.3 | Guide p.51 |
| Conserve Memory (3.10+) | Off, On | See section 5 | Guide p.13 |
| Cache size | 512 KB, Off, 1024 KB, 2048 KB | Section 12 | Guide p.51 |
| Cookies | Receive, Do not receive, Verify | | Guide p.51 |
| Flash | can be disabled | Movies do not play | Device |

On the test console the display modes are under `View > Display Mode`, and images,
animation, JavaScript, Flash and Conserve Memory under `Tools > Settings > View Settings`
[Device; the wording may differ by firmware and language].

## 3. HTML

The guide claims HTML 4.01, XHTML 1.1 and XHTML Basic [p.8].

### 3.1 Elements the guide lists as available [p.41-43]

| Group | Elements |
|---|---|
| Document | `HTML HEAD TITLE META BASE LINK STYLE SCRIPT BODY` |
| Blocks | `DIV H1 H2 H3 H4 H5 H6 ADDRESS P BR HR PRE CENTER BLOCKQUOTE PLAINTEXT XMP` |
| Inline | `SPAN EM STRONG DFN CODE SAMP KBD VAR CITE ABBR ACRONYM Q SUB SUP INS DEL BDO TT I B BIG SMALL STRIKE S U FONT BASEFONT` |
| Motion | `BLINK MARQUEE` |
| Lists | `UL OL LI DL DT DD DIR MENU` |
| Tables | `TABLE CAPTION COLGROUP COL THEAD TBODY TFOOT TR TH TD` |
| Links, images | `A IMG IMAGE MAP AREA` |
| Embedding | `OBJECT PARAM APPLET EMBED NOEMBED` |
| Forms | `FORM INPUT BUTTON SELECT OPTGROUP OPTION TEXTAREA LABEL FIELDSET` |
| Frames | `FRAMESET FRAME NOFRAMES IFRAME` |

`NOSCRIPT` and `LEGEND` are not in the guide's list.

**[Firmware] The engine's own tag table** also contains `noscript`, `legend`, `nobr`, `wbr`,
`bgsound` and `isindex`. It has no `canvas`, `audio`, `video`, no HTML5 sectioning elements
and no SVG shape elements. A name in the table means the parser knows it; what it does with
`bgsound` (background sound) has not been tried.

### 3.2 Attributes the guide lists as unsupported [p.41-43]

| Element | Unsupported attributes |
|---|---|
| every element | `ondblclick`, `xml:lang`, `xmlns` |
| `HTML` | `fragments` (as printed) |
| `HEAD` | `profile` |
| `META` | `scheme` |
| `BODY`, `DIV` | `nowrap` |
| `BDO` | `lang` |
| `UL`, `LI`, `DL`, `DIR`, `MENU` | `compact` |
| `OL` | `compact`, `segnum` |
| `TABLE` | `summary`, `bordercolordark`, `bordercolorlight`, `cols`, `hspace`, `vspace` |
| `CAPTION` | `valign` |
| `THEAD`, `TFOOT` | `align`, `char`, `charoff`, `valign` |
| `TBODY` | `char`, `charoff` |
| `COLGROUP`, `COL` | `align`, `char`, `charoff` |
| `TR` | `char`, `charoff`, `width`, `bordercolordark`, `bordercolorlight` |
| `TH`, `TD` | `headers`, `scope`, `abbr`, `axis`, `char`, `charoff`, `bordercolordark`, `bordercolorlight` |
| `IMG` | `longdesc` |
| `A` | `hreflang`, `type`, `rel`, `rev`, `charset` |
| `LINK` | `style`, `onclick`, mouse and key handlers, `hreflang`, `rev`, `target`, `charset` |
| `AREA` | `alt` |
| `OBJECT` | `classid`, `codebase`, `codetype`, `archive`, `standby`, `tabindex`, `align`, `border`, `accesskey`, `code` |
| `PARAM` | `valuetype` |
| `APPLET` | `codebase`, `code`, `name`, `archive`, `object`, `width`, `height`, `id`, `class`, `title`, `style`, `alt`, `align`, `hspace`, `vspace`, `mayscript`, `src` |
| `EMBED` | `align`, `alt`, `border`, `code`, `codebase`, `frameborder`, `name`, `palette`, `pluginspage`, `pluginurl`, `units`, `optional_parm` (as printed) |
| `FONT`, `BASEFONT` | `face` |
| `PRE` | `width`, `cols`, `wrap` |
| `INS`, `DEL` | `datetime` |
| `MARQUEE` | `truespeed` |
| `STYLE` | `xml:space` |
| `OPTGROUP` | `style` |
| `TEXTAREA` | `onselect` |
| `LABEL` | `onfocus`, `onblur` |
| `FIELDSET` | `align` |
| `FRAMESET` | `framespacing` |
| `FRAME` | `longdesc` |

### 3.3 Notes

- `MARQUEE` scrolls text with no script. `direction` and `scrollamount` were used
  successfully [Device].
- Image maps (`MAP`, `AREA`, `usemap`) are used by Sony's players for clickable regions
  [Sony code].
- Images given both `id` and `name` are addressed from script as `document.<name>`
  [Sony code].
- `OBJECT` must be written with `type` and `data`, since `classid` is ignored.
- [Firmware] The attribute table includes the old presentational attributes `bgproperties`,
  `bordercolor`, `leftmargin`, `rightmargin`, `topmargin`, `bottommargin`, `hidden`,
  `tabbable`, `wrap`, and for `MARQUEE`: `behavior`, `direction`, `loop`, `scrollamount`,
  `scrolldelay`.

## 4. CSS

The guide claims CSS1 and part of CSS2 [p.10].

### 4.1 Unsupported properties and selectors [p.43]

| Kind | Listed as unsupported |
|---|---|
| Selectors | `:lang()`, `:first-letter`, `:first-line`, `:before`, `:after` |
| Generated content | `content`, `quotes`, `counter-reset`, `counter-increment`, `marker-offset` |
| Sizing | `height`, `min-height`, `max-height`, `min-width`, `max-width` |
| Fonts and text | `font-stretch`, `font-size-adjust`, `text-shadow`, `letter-spacing`, `word-spacing`, `text-transform`, `unicode-bidi` |
| Tables | `table-layout`, `speak-header` |
| Interface | `cursor`, `outline`, `outline-width`, `outline-style`, `outline-color` |
| Printing | `size`, `marks`, `page`, `page-break-before`, `page-break-after`, `page-break-inside`, `orphans`, `windows` (as printed) |
| Audio | `volume`, `speak`, `speak-numeral`, `speak-punctuation`, `pause`, `pause-before`, `pause-after`, `cue`, `cue-before`, `cue-after`, `play-during`, `azimuth`, `elevation`, `speech-rate`, `voice-family`, `pitch`, `pitch-range`, `stress`, `richness` |
| WAP | `-wap-accesskey` |

**A contradiction to test:** `height` is in this list, yet Sony's own player style sheets
set `height` on positioned boxes [Sony code]. Either it works in at least some cases, or
Sony wrote declarations that did nothing.

### 4.2 Supported properties with unsupported values [p.43-44]

| Property | Values listed as unsupported |
|---|---|
| `position` | `relative` |
| `display` | `list-item`, `marker`, `run-in`, `compact`, `table`, `inline-table`, `table-row-group`, `table-column`, `table-column-group`, `table-header-group`, `table-footer-group`, `table-row`, `table-cell`, `table-caption` |
| `overflow` | `scroll`, `auto` |
| `clip` | a shape, `inherit` |
| `visibility` | `collapse` |
| `text-align` | `justify`, a string |
| `font` | `icon`, `menu`, `message-box`, `small-caption`, `status-bar` |
| `list-style-type` | `hebrew`, `armenian`, `georgian`, `cjk-ideographic`, `hiragana`, `katakana`, `hiragana-iroha`, `katakana-iroha`, `inherit` |
| `caption-side` | `left`, `right` |
| `border-spacing` | `inherit` |
| `empty-cells` | `show`, `inherit` |

### 4.3 What Sony's players actually declare [Sony code]

`position: absolute`, `left`, `top`, `width`, `height`, `margin`, `color`, `text-align`,
`overflow: hidden`, `line-height`, `font-family`, `font-weight`, `font-style`, `font-size`,
`background-image`, `background-repeat`, `vertical-align`.

`position: absolute` and `z-index` were also seen working on an ordinary page [Device].

### 4.4 What the style sheet parser knows [Firmware]

Recognised by name. Whether each one changes what is drawn is a separate question, and the
unsupported lists above still apply.

| Kind | Names found |
|---|---|
| Pseudo-classes and elements | `:link :visited :hover :active :focus :first-child :lang :before :after :first-letter :first-line` |
| At-rules | `@import @media @page @font-face @charset` |
| Media types | `all aural braille embossed handheld print projection screen tty tv` |
| Units | `px em ex pt pc in cm mm deg rad grad ms s Hz kHz` |
| Functions | `rgb() url() counter() attr() rect() format() local()` |
| Colours | 142 named colours and the CSS2 system colours (`ButtonFace`, `WindowText` and so on) |

- `:hover`, `:active` and `:focus` are not on the guide's unsupported list, so **pointer
  hover effects without script are worth trying**.
- **CSS marquee.** The engine knows `display: -wap-marquee`, `-wap-marquee-style` (`scroll`,
  `slide`, `alternate`), `-wap-marquee-loop` (a number or `infinite`), `-wap-marquee-dir`
  and `-wap-marquee-speed`. The guide lists only their *script* bindings as unsupported.
  Untested.
- The `@font-face` descriptor names are present, which does not show that any downloadable
  font format can be loaded.
- Which media type the PSP matches (`screen` or `handheld`) has not been established.

### 4.5 CSS3

The browser predates it, and the guide claims none of it. No `border-radius` or `opacity`
string exists in the engine [Firmware]. [Inference] Expect no flexbox, grid, box shadows,
gradients, transforms, transitions, keyframe animations or media *queries* (the `@media`
support above is for media types).

## 5. Images and animation

[Firmware] The browser core's MIME table also names `image/x-xbitmap`, `image/bmp`,
`video/x-mng` and `image/svg+xml`. A name there does not mean the format is drawn: the
engine has no SVG shape elements, and the guide says MNG is unsupported.

Supported formats [Guide p.13]:

| Format | Details |
|---|---|
| GIF | 87a and 89a; interlaced or not; transparent colour; animation |
| PNG | interlaced or not; transparent colour; alpha transparency. Animated PNG (MNG) is not supported |
| JPEG | baseline and progressive |

- Displaying an image temporarily needs **width x height x 4 bytes** of heap memory, however
  small the file [Guide p.14].
- If an image cannot be displayed, a mark is shown in a space of its size [Guide p.14].
- With **Conserve Memory** on: images are decoded in 16-bit colour; an image whose width x
  height exceeds 130,560 pixels is decoded down so as not to exceed it; PNG alpha
  transparency is disabled [Guide p.13]. 130,560 is exactly 480 x 272.
- **Frame animation from script:** Sony's players animate by assigning a new file name to
  `document.<image>.src`, one frame every 200 ms [Sony code].
- Animated GIFs used processor time even while nothing else on the page changed [Device;
  section 15].

## 6. Text

### 6.1 Font sizes [Guide p.10-11]

There are five fonts, called size 0 (smallest) to size 4. Content may ask for any size; the
browser maps the request onto one of the five according to the user's character size.

For point sizes, the value is first multiplied by 1 (Large), 3/4 (Standard) or 1/2 (Small):

| Resulting points | Font used |
|---|---|
| 16 or more | 4 |
| 12 to 15 | 3 |
| 10 to 11 | 2 |
| 8 to 9 | 1 |
| 7 or less | 0 |

For HTML `size` values and CSS keywords:

| Requested | Large | Standard | Small |
|---|---|---|---|
| `7` | 4 | 4 | 3 |
| `6`, `xx-large` | 4 | 3 | 2 |
| `5`, `x-large` | 3 | 2 | 0 |
| `4`, `large` | 3 | 1 | 0 |
| `3`, `medium` | 2 | 1 | 0 |
| `2`, `small` | 1 | 0 | 0 |
| `1`, `x-small` | 0 | 0 | 0 |
| `xx-small` | 0 | 0 | 0 |

At the default (Standard) setting, sizes 3 and 4 therefore look identical, as do sizes 1
and 2.

### 6.2 Font families and styles [Guide p.11-12]

- For Latin text only, the family can be chosen: `Roman`, `Arial`, `Serif`, `Sans-Serif`.
  It must be set with a style (`<span style="font-family:Roman">`), not `<font face>`.
- Italic and bold (and font weight) work for Latin text only.

### 6.3 Character sets [Guide p.12-13]

US-ASCII, ISO-8859-1, -2, -3, -4, -5, -7 and -9, Windows-1250, -1251, -1252, -1253, -1254
and -1257, KOI8-R, GB2312, GBK, GB18030, Big5, EUC-KR, ISO-2022-JP, Shift_JIS, EUC-JP,
UTF-8.

The Central European, Southern European, Baltic, Greek, Turkish and KOI8-R sets are marked
as partly undisplayable with the built-in fonts (for example ISO-8859-2 and Windows-1253).

**Always declare the character set**, in a META tag:

    <meta http-equiv="Content-Type" content="text/html; charset=utf-8">

Without it behaviour is undefined: depending on the release the browser may follow the
console's language or always use UTF-8. A framed page is not guaranteed to inherit the
character set of the outer page.

### 6.4 Text entry [Guide p.17-18]

- Entry uses the on-screen keyboard, limited to 512 characters for addresses, form fields
  (`text`, `password`, `file`, `textarea`, fields inside Flash) and file names, and 256 for
  authentication fields and JavaScript `prompt()`.
- Input languages depend on the console language: German, English, Spanish, French,
  Italian, Dutch, Portuguese, Russian, Japanese, and Korean (2.50+).
- `maxlength` counts **bytes**. To accept N multibyte characters, set it to 3 x N, and check
  the length yourself, since 3 x N single-byte characters will then also fit.

## 7. JavaScript and the DOM

The guide claims part of JavaScript 1.5 and ECMAScript 3rd edition [p.10, 44], DOM level 1
and part of DOM level 2 [p.10].

### 7.1 Language features listed as unsupported [p.44]

| Object | Unsupported |
|---|---|
| every object | `toSource()` |
| `Object` | the methods `eval()`, `watch()`, `unwatch()` |
| `Function` | `arity` |
| `arguments` | `caller` |
| `RegExp` | `$1`-`$9`, `input`, `lastMatch`, `lastParen`, `leftContext`, `rightContext`, `multiline`, `toString()`, `compile()` |
| `Error` | `MemoryError` |
| statements | `import`, `export` |

The `eval` entry is the *method on objects*. The **global `eval()` function works**: Sony's
players rely on it [Sony code].

[Inference] Features newer than ECMAScript 3 should be assumed missing: `let`, `const`,
arrow functions, classes, template strings, promises, `JSON`, `forEach`/`map`/`filter`,
array `indexOf`, string `trim`, `Date.now`, `Array.isArray`.

### 7.2 Features seen in working code

| Feature | Seen in |
|---|---|
| `var`, functions, `for`, `Math`, `new Date().getTime()` | Device |
| Object literals, `new Array(...)`, `slice`, `unshift`, `escape`, `unescape`, global `eval` | Sony code |
| `setTimeout` and `setInterval`, with a function or a string; `clearTimeout` | Sony code, Device |
| `document.write` | Sony code, Device |
| `document.getElementById` | Sony code, Device |
| `element.firstChild.nodeValue = "..."` to change visible text | Sony code |
| `element.style.fontSize` | Sony code |
| `element.style.left`, `.top`, `.visibility` | Sony code (`left`), Device (all) |
| `document.<imageName>.src = "..."` and `document.<imageName>.style.left` | Sony code |
| `window.onload`, `window.onunload` | Sony code |
| `window.open` | Sony code |
| `document.cookie` (read and write), `location.pathname` | Sony code |
| `location.href`, `location.search` | Device |
| `navigator.appName`, `navigator.mimeTypes[type].enabledPlugin` | Sony code |

### 7.3 DOM members listed as unsupported [p.44-50]

| Interface | Unsupported |
|---|---|
| `Navigator` | `cookieEnabled`, `oscpu`, `vendor`, `vendorSub`, `javaEnabled()`, `taintEnabled()`, preference methods |
| `MimeTypeArray` | `name` |
| `Screen` | `availLeft`, `availTop` |
| `Window` attributes | `crypto`, `defaultStatus`, `locationbar`, `menubar`, `offscreenBuffering`, `outerHeight`, `outerWidth`, `pageXOffset`, `pageYOffset`, `personalbar`, `screen`, `screenX`, `screenY`, `scrollbars`, `status`, `statusbar`, `toolbar` |
| `Window` methods | `atob`, `btoa`, `blur`, `focus`, `find`, `print`, `captureEvents`, `releaseEvents`, `routeEvent`, `handleEvent`, `moveBy`, `moveTo`, `resizeBy`, `resizeTo`, `setHotKeys`, `setResizable`, `setZOptions`, external capture methods |
| `Window` handlers | `onabort`, `onclose`, `ondragdrop`, `onerror`, `onkeyup`, `onmove`, `onpaint`, `onreset`, `onresize`, `onscroll`, `onselect`, `onsubmit`, and `new window()` (as printed) |
| `History` | `current`, `next`, `previous` |
| `Bar`, `Crypto`, `Layer` | everything |
| `Document` | `doctype`, `createElement`, `createTextNode`, `createAttribute`, `createComment`, `createCDATASection`, `createDocumentFragment`, `createEntityReference`, `createProcessingInstruction`, `importNode`, all `*NS` methods |
| `Node` | `appendChild`, `insertBefore`, `removeChild`, `replaceChild`, `cloneNode`, `hasAttributes`, `normalize`, `isSupported`, `localName`, `prefix`, `namespaceURI` |
| `Element` | `hasAttribute`, `removeAttribute`, `removeAttributeNode`, `setAttributeNode`, `normalize`, all `*NS` methods |
| `NamedNodeMap` | `setNamedItem`, `removeNamedItem`, `*NS` methods |
| `CharacterData` | `appendData`, `insertData`, `deleteData`, `replaceData` |
| `Attr` | `ownerElement` |
| whole interfaces | `Text`, `Comment`, `CDATASection`, `DocumentType`, `Notation`, `Entity`, `EntityReference`, `ProcessingInstruction` ("All" under attributes) |
| `DOMException`, `DOMImplementation`, `DocumentFragment` | `code`; the latter two are listed with no detail |
| `EventTarget` | `addEventListener`, `removeEventListener` |
| `Event` | `data`, `height` (printed incompletely), `layerX`, `layerY`, `modifiers`, `pageX`, `pageY` |
| `UIEvent` | `detail`, `initUIEvent()` |
| `MouseEvent` | `altKey`, `ctrlKey`, `metaKey`, `shiftKey`, `button`, `relatedTarget`, `initMouseEvent()` |
| `HTMLDocument` | `formName`, `height`, `ids`, `layers`, `tags`, `captureEvents`, `releaseEvents`, `routeEvent`, `handleEvent`, `getSelection` |
| `HTMLAnchorElement` | `text`, `x`, `y` |
| `HTMLInputElement` | `length`, `select()`, `handleEvent()` |
| `HTMLOptionElement` | `new Option()` |
| `HTMLTableElement` | `createCaption`, `createTHead`, `createTFoot`, the matching delete methods, `insertRow`, `deleteRow` |
| table sections and rows | `insertRow`, `deleteRow`, `insertCell`, `deleteCell` |
| frame, iframe, object | `contentDocument` |
| `HTMLScriptElement` | `event`, `htmlFor` |
| `HTMLAppletElement` | everything |
| style from script | `azimuth`, `borderCollapse`, `borderSpacing`, `bottom`, `captionSide`, `clip`, `content`, `counterIncrement`, `counterReset`, `cue`, `cueAfter`, `cueBefore`, `cursor`, `elevation`, `emptyCells`, `fontSizeAdjust`, `fontStretch`, `fontVariant`, `letterSpacing`, `markerOffset`, `marks`, `maxHeight`, `maxWidth`, `minHeight`, `minWidth`, `orphans`, `outline` (and colour, style, width), `overflow`, `page`, `pageBreakAfter/Before/Inside`, `pause`, `pauseAfter`, `pauseBefore`, `pitch`, `pitchRange`, `playDuring`, `quotes`, `richness`, `right`, `size`, `speak` (and header, numeral, punctuation), `speechRate`, `stress`, `tableLayout`, `textShadow`, `textTransform`, `voiceFamily`, `volume`, `windows`, `wordSpacing`, `-wap-marquee` (and style, loop, dir, speed), `-wap-accesskey`, `-wap-input-format`, `-wap-input-required` |

Element event handlers listed as unsupported [p.48]:

| Element | Handlers |
|---|---|
| `<link>` | `onclick`, `onkeydown`, `onkeyup`, `onmousedown`, `onmouseout`, `onmouseover`, `onmouseup` |
| `<form>` | `onclick`, key handlers, mouse handlers, `onsubmit`, `onreset` |
| `<input>` | `onselect` |
| `<label>` | `onfocus`, `onblur` |
| `<img>` | `onabort`, `onerror` |
| `<object>` | `onclick`, key handlers, mouse handlers |
| every element | `ondblclick` |

### 7.4 What the engine really implements [Firmware]

`LIBWWW.PRX` has a table of script method names, each with the code that runs it. Many of
them lead to one shared routine that does nothing but **raise an error**. Calling one of
these is not a silent no-op. [Inference] Expect the running script to stop at that line.

**DOM and element methods**

| Result | Methods |
|---|---|
| Raise an error | `add addEventListener appendChild appendData cloneNode createAttribute createCDATASection createCaption createComment createDocumentFragment createElement createEntityReference createProcessingInstruction createTFoot createTHead createTextNode deleteCaption deleteCell deleteData deleteRow deleteTFoot deleteTHead insertBefore insertCell insertData insertRow normalize removeAttribute removeAttributeNode removeChild removeEventListener removeNamedItem replaceData setAttributeNode setNamedItem splitText` |
| Have real code | `blur clear click close createEvent dispatchEvent focus getAttribute getAttributeNode getElementById getElementsByName getElementsByTagName getNamedItem hasChildNodes hasFeature item namedItem open remove replaceChild reset select setAttribute submit substringData toString valueOf write writeln` |

**Window-level methods**

| Result | Methods |
|---|---|
| Raise an error | `blur captureEvents focus moveBy moveTo preference print random resizeBy resizeTo savePreferences signText find javaEnabled taintEnabled` |
| Have real code | `alert assign back clearInterval clearTimeout close confirm forward go home open prompt refresh reload replace scroll scrollBy scrollTo setInterval setTimeout stop toString valueOf` |

- `history.current`, `next` and `previous` return nothing.
- The style sheet object's `disabled`, `href`, `length`, `media`, `mediaText`, `ownerNode`,
  `parentStyleSheet`, `title` and `type` are empty shells, so switching themes through
  `document.styleSheets` will not work.
- `window.scrollTo`, `scrollBy` and `scroll` have real code: **script-driven scrolling** is
  worth trying.
- `element.style` has names for essentially all CSS2 properties. A name existing does not
  mean that setting it redraws anything.

**`innerHTML` is not an HTML parser here.** It acts only on the element's **first child**,
and only when that child is a plain text node. It then reads or writes that node's text,
exactly as `element.firstChild.nodeValue` does. So:

    <div id="a">score</div>        a.innerHTML = "<b>9</b>"   shows the characters <b>9</b>
    <div id="b"></div>             b.innerHTML = "9"          does nothing
    <div id="c"><b>x</b></div>     c.innerHTML = "9"          does nothing
    <div id="d">Hi <b>x</b></div>  d.innerHTML = "Yo "        changes only "Hi "

This matches the tags seen as literal text on the console [Device].

**`replaceChild` works only between two text nodes**: it copies the new node's text into the
old one. Any other combination raises an error. The guide does not list it as unsupported.

**`XMLHttpRequest` does not exist.** The name is in none of the browser modules, and neither
is `ActiveXObject`.

**Loading a script after the page has loaded.** A 2007 forum post describes creating a
`<script>` element from script as an AJAX substitute. On 6.60 that cannot work, because
`createElement` and `appendChild` both raise errors. The post may concern other firmware or
may be wrong. Other ways to fetch new data without leaving the page, all untested: change
the `src` of an existing image (the reply's width and height can carry numbers), load a
hidden `IFRAME`, or change the `src` of a `<script>` element already in the page.

`offsetLeft`, `offsetTop`, `offsetWidth` and `offsetHeight` have real code. One layout check
using `offsetLeft` did not behave as expected [Device]; the cause is unknown.

### 7.5 What to do

- **Do not add or remove elements with DOM methods.** Put every element in the HTML and show
  or hide it, or generate it with `document.write` while the page loads.
- **Change text** through `element.firstChild.nodeValue`. The element must already contain
  text; Sony's players put a `&#32;` placeholder in each.
- **Set events** as HTML attributes or properties, never with `addEventListener`.

## 8. Plug-ins and Java

The guide lists three plug-ins [p.15]. They are **part of the system software**: there is
nothing for a user to download or install.

| Plug-in | MIME type | From | Purpose |
|---|---|---|---|
| Flash Player | `application/x-shockwave-flash` | 2.70 | plays SWF movies |
| PSP plug-in | `application/x-psp-plugin` | 2.70 | lets a page talk to the game that opened the browser |
| PSP extended plug-in | `application/x-psp-extplugin` | 2.80 | lets a page query the console and browser |

Some firmware versions ask the user to confirm before a plug-in starts [p.15].

Detect a plug-in before embedding it:

    if (navigator.mimeTypes && navigator.mimeTypes["application/x-psp-extplugin"]) {
        if (navigator.mimeTypes["application/x-psp-extplugin"].enabledPlugin) {
            document.write('<object name="pspext" type="application/x-psp-extplugin"></object>');
        }
    }

The two PSP objects currently leave a blank space where they are written, so Sony's samples
place this script after the content [p.35, 40].

### 8.1 Flash Player [Guide p.29-31]

- Version 6 (6,0,72,27), as of system software 5.00.
- Input: analog stick and Enter as a one-button mouse (move, click, drag and drop), d-pad
  as cursor keys, on-screen keyboard for text boxes.
- Device fonts in the browser's five sizes, so layouts may differ from a PC.
- Sound: PCM, ADPCM, MP3, through speaker or headphones.
- **Not supported:** video (H.263, Sorenson, Motion JPEG); communication between JavaScript
  and Flash (LiveConnect); transparent background (`wmode="transparent"`); streaming;
  XMLSocket; Flash Communication Server, HTTP tunnelling and screen sharing; clipboard;
  context menu; printing.
- Memory use averages about **three times the SWF file size**; keep the Flash on one page
  within about 1.5 MB.
- External data (for example `loadVariable()`) may arrive with different timing than on a
  PC, so confirm that loading has finished.
- A `mouseout` may not fire when objects sit on the edge of the movie.
- ActionScript recursion is cut off at a shallower depth than on a PC.

[Firmware] **No SWF-embedded video of any codec, Screen Video included** (6.60
`MM_FLASH.PRX`, read statically):

- `System.capabilities` is built with `hasStreamingVideo` and `hasEmbeddedVideo` false
  (function at `0x6bb38`; `SV=f&EV=f` in the server string). `hasMP3` and `hasAudio` are true.
- The SWF tag dispatcher (`0x636a0`, tables at `0xca524` and `0xca434`) has no handler for
  `DefineVideoStream` (60) or `VideoFrame` (61). Both are skipped.
- The decoder classes named in the module are audio only (PCM, ADPCM, MP3).

For moving footage, use one bitmap per frame on the timeline (the bitmap tags 6, 20, 21,
35 and 36 are handled) with MP3 stream sound (tags 18/45 and 19). Sound is not yet tried on a PSP.
[Inference] FLV through `NetStream` should not show a picture either; that path was not traced.

[Device] A clip of one JPEG per frame that ran out of memory as a single movie played when cut
into one-second movies, each loaded with `loadMovie` into the same level (PSP-1000). It paused
at every change while the next one downloaded. `tools/split_clip.py` now alternates two levels
and downloads each movie while the one before plays; whether the PSP keeps playing during a
download has not yet been tested.

[Device] An uncompressed version 6 SWF generated by a script played correctly. When Flash is
switched off, `navigator.mimeTypes[...].enabledPlugin` still reported it, so that test does
not detect a disabled player.

### 8.2 PSP plug-in: talking to the calling application [Guide p.32-35]

Only works when a game or application opened the browser and asked for this. **It is
disabled when the browser is started from the XMB.**

    <object name="psp" type="application/x-psp-plugin"></object>

| Call | Effect |
|---|---|
| `psp.save(value)` | writes `value`, converted to a string, into the application's buffer. An array `[1,2,3]` arrives as `1,2,3`. Each call overwrites the previous one |
| `psp.exit()` | closes the browser, as if the user had quit |

This turns a web page into an input form or menu for a PSP program: the page collects a
choice, saves it and closes the browser.

### 8.3 PSP extended plug-in [Guide p.36-40]

Works even when the browser is started from the XMB.

| Call | Returns | From |
|---|---|---|
| `pspext.sysGetEnv(name)` | the value of a request header the PSP sends: `x-psp-productcode`, `x-psp-browser`, `x-psp-application` or `User-Agent` | 2.80 |
| `pspext.sysGetHeapUsePeak()` | peak content-heap use in bytes, counting all tabs and the system's own use | 2.80 |
| `pspext.sysGetTotalHeapSize()` | total content heap in bytes | 3.70 |

Applications may register further functions on this object [p.36]. Internet Radio is one
that does (section 9).

**Methods the guide does not mention [Firmware].** The browser application registers more
functions on the same object:

| Method | What the name suggests |
|---|---|
| `sysGetTMErrorURL` | error page of the content filtering service |
| `sysAuthOpen`, `sysAuthClose`, `sysHtmlviewerAuthOpen`, `sysHtmlviewerAuthClose` | a console authentication handshake |
| `sysGetAccessPointInfo`, `sysGetAccessPointInfoList` | network connection details |
| `sysGetProductId` | console identifier |
| `sysHtmlviewerGetDeviceID` | console identifier |
| `sysHtmlviewerSetProxyConf`, `sysHtmlviewerGetTMService`, `...SetTMService`, `...GetTMSubStatus`, `...SetTMSubStatus`, `...GetTMFirstAccessURL` | proxy and content filter settings |

Do not count on the authentication or access point methods. The access point code reads a
64-digit hexadecimal argument and passes it to the system's authentication library, so it
appears to need a secret held by Sony's services. The code also refers to the host
`px.ifilter.jp` (a Japanese content filter). Which methods check what was not fully traced.

### 8.4 Java

What the sources say:

- The guide lists `APPLET` among the available elements, but marks as unsupported nearly
  every attribute an applet needs, **including `code` and `object`**, the two ways to say
  which class to run [p.42].
- It marks the whole `HTMLAppletElement` interface and `navigator.javaEnabled()` as
  unsupported [p.44, 48].
- No Java plug-in appears in the plug-in list [p.15].
- A 2009 Japanese summary states that Java applets are not supported [Third party:
  <https://jblog27.blogspot.com/2009/05/psp-web-browser-specs.html>].

[Firmware] A search of the 6.60 modules agrees:

- The browser core's MIME table contains `application/x-java`, next to `application/pdf` and
  `application/x-director`, which the browser does not play either.
- The engine knows the `applet` tag and the `HTMLAppletElement` class name.
- There is no sign of a Java virtual machine or Java class names in any module supplied.
- `javaEnabled()` leads to an error routine.

Conclusion: **the browser cannot run Java applets.** (PSPKVM, sometimes mentioned, is a
separate homebrew Java ME machine, unrelated to the browser.)

## 9. Internet Radio mode

Firmware 3.80 added Internet Radio players. **A radio player is a web page running in this
browser** in a special mode, where the `application/x-psp-extplugin` object offers many more
methods [Sony code; Third party]. The players were launched from the XMB's Internet Radio
menu through `.prs` files.

This API is **not available to a page opened in the normal Internet Browser** [Third party:
<https://moriyoshi.hatenablog.com/entry/20080119/1200718924>]. [Firmware] The `sysRadio*`
names are in `radioshack_plugin.prx` and not in the normal browser's modules.

The method names are confirmed by Sony's players. The descriptions below come from the
archivist's reimplementation, which says it is adapted from Sony's documentation
(<https://github.com/ticky/psp-radio>, `psp-radio-api/src/index.js`). Read that file for
parameters and ranges.

| Area | Methods (all begin `sysRadio`) | What they do |
|---|---|---|
| Playback | `PlayStream`, `PlayPls`, `PlayM3u`, `Stop` | play a stream or playlist URL |
| Status | `GetPlayerStatus`, `GetStreamBufferLevel`, `GetNetworkBandQuality` | state, buffer and link quality |
| Stream data | `GetStreamTitle`, `GetContentMetaInfo`, `GetStreamUrl`, `GetStreamIpAddress`, `GetStreamPort`, `GetRelatedPageUrl`, `GetBitRate`, `GetSamplingRate` | information about what is playing |
| Volume and meters | `SetMasterVolume`, `SetSubVolume`, `Get{Left,Right}Audio{Peak,Average}Level`, `GetAudioSoundDistortionRate` | levels, for drawing VU meters |
| Sound generation | `SetSineWaveOscillatorFrequencyAndVolume` (can key Morse code), `SetWhiteNoiseOscillatorVolume`, `PlayEffectSound` | tones, static, a click |
| Effects | `SetAudioShiftWidth`, `SetAudioCutOffWidth`, `SetAudioPitchShiftWidth` | alter the audio |
| HTTP | `PrepareForHttpGet(url, userAgent, maxLength, charsetConversion)`, `GetHttpGetStatus` (1 busy, 0 done, -1 failed), `GetHttpGetResult`, `HttpGetTerminate` | fetch text from script |
| Strings | `PrepareForStrOperation`, `StrLength`, `StrIndexOf`, `StrSlice`, `StrCharCodeAt`, `StrOperationTerminate`, `CharacterEntityConvert`, `CharacterCodeConvert` | byte-based string handling; SJIS/EUC-KR conversion |
| Controls | `GetAnalogStickXValue`, `YValue` (-128 to 127), `AngleValue`, `RadiusValue`, `GetStartButtonToggleStatus` | **read the analog stick and START directly** |
| Console | `BackLightAlwaysOn`, `Sleep`, `GetSystemStatus`, `BusyIndicator`, `CaptureScreenShot` | backlight, sleep, busy icon, screenshot |
| Memory Stick | `PrepareForScanDir`, `ScanDir`, `GetMediaInOutStatus` | list files in a directory |
| Debug | `SetDebugMode`, `DebugLog`, `SetDebugLogTextStyle`, `ClearDebugLog` | on-screen log |
| Version | `GetPlayerCoreVersionInfo`, `CapabilityCheck(id)` | feature detection |

**Making your own player.** A `.prs` file (magic `PRSF`) in `/PSP/RADIOPLAYER` holds a title,
icon and the player page's URL. A link to a `.prs` file is downloaded into that folder by the
browser [Guide p.21]. A blogger repointed a Sony `.prs` at their own page by editing the URL
in a binary editor, without making it longer, and called this API from it [Third party, 2008;
their published header table is admittedly partly wrong]. Third-party players such as
FreeRadio exist, and use directory scanning to load plug-in scripts from the Memory Stick.
This has not been tried as part of this reference.

## 10. Identifying the PSP

### 10.1 User-Agent [Guide p.24]

    Mozilla/4.0 (PSP (PlayStation Portable); 2.00)

The `2.00` is **not** the firmware version; Sony planned not to change this string with
system updates. A simple test is `navigator.userAgent.indexOf('PSP') >= 0`.

### 10.2 `Accept-Language`

Follows the console's display language: `de en es fr it nl pt ru ja ko`, and `zh-cn`,
`zh-tw` (2.70+).

### 10.3 The custom headers [Guide p.25-27]

The PSP adds these to its requests, so a server can tailor the page. A page without server
code (static hosting) reads them with `pspext.sysGetEnv()` instead.

**`x-psp-productcode`** (2.50+): the market the console was sold for. It is fixed for a
given console, whatever the user does. Use it to pick a regional page or default language.

| Value | Market |
|---|---|
| `J1` | Japan |
| `UC2` | North America |
| `CEL` | European countries |
| `CEK` | United Kingdom |
| `KR2` | Korea |
| `MX2` | Mexico |
| `AU3` | Australia and New Zealand |
| `E12` | South Asia |
| `TW1` | Taiwan |
| `RU3` | Russia |
| `CN9` | China |
| `TOOL` | development hardware |

**`x-psp-browser`** (2.50+): browser version and how it was started. Example:

    x-psp-browser: 5.00 (LU; system=5.00)

The leading number is the browser's system software version, which may lag behind the
console's after minor updates. Inside the parentheses, in no defined order:

| Item | Meaning |
|---|---|
| `LX` | started from the XMB |
| `SX` | started from an application on the XMB |
| `LU` | started from an application on a UMD or Memory Stick |
| `system=x.xx` | system software version (2.80+ for LX and SX, 3.00+ for LU) |

Uses: decide whether Flash (2.70), the extended plug-in (2.80) or the heap-size call (3.70)
exist; show "return to game" controls only when launched by an application (`LU`, `SX`).

**`x-psp-application`** (2.60+): a string chosen by the application that opened the browser,
passed through unchanged. Example:

    x-psp-application: Everybodys Golf Portable/1.0.0 (UCJS-10001)

A game's web site can use it to show content only to that game, or per version.

[Inference] All of these are ordinary request headers that any client can forge, so they are
unsuitable as security.

**`x-psp-environment`** (not in the guide) [Firmware]: the value `ap=PS Spot` is added when
the connection matches the name `PS Spot`, Sony's public hotspot service.

### 10.4 `navigator` [Guide p.27-28]

| Property | Value |
|---|---|
| `userAgent` | the string above |
| `appCodeName` | `Mozilla` |
| `appName` | `PSP (PlayStation Portable) Internet Browser` |
| `appVersion` | `2.00` |
| `platform` | `PSP` |
| `language` (3.70+) | same codes as `Accept-Language` |

### 10.5 URL schemes and content types in the firmware [Firmware]

- Schemes named by the browser core: `http https file data javascript about mailto tel pict
  cid`. The browser application also recognises `exit:` and `psns:`, behind a condition that
  was not decoded. Naming a scheme does not mean a link with it does anything.
- The browser application treats these types specially: `application/x-psp-dstartup` and
  `application/vnd.sony.dstartup` (with `.xpd` and `.xds`, handled by `dd_helper`),
  `application/rss+xml`, `application/rdf+xml`, `.opml`, `application/x-psp-theme`,
  `application/x-psp-update`, `application/x-psp-radio-skin`.

## 11. Being launched by a game or application

Programs open the same browser through the system utility `sceUtilityHtmlViewerInitStart`.
What they pass changes what your page can do. Field names are from the homebrew PSP SDK
header `psputility_htmlviewer.h` (<https://github.com/pspdev/pspsdk>), which was written by
reverse engineering.

| Parameter | Controls |
|---|---|
| `memaddr`, `memsize` | the memory pool given to the browser, and so how large a page can be |
| `initialurl`, `homeurl` | start and home pages |
| `numtabs` | 1 to 3 |
| `interfacemode` | full, limited or no browser interface |
| `cookiemode` | off, on, ask, or system default |
| `textsize`, `displaymode` | initial character size and display mode |
| `connectmode`, `disconnectmode` | how the network connection is chosen and dropped |
| `dldirname`, `dlfilename`, `uldirname`, `ulfilename` | download and upload locations |
| `memused` | field for the memory the browser used |

Option flags: open the SCE start page; disable startup limits; disable the exit dialog,
the cursor, the download dialogs (start, destination, completion); lock the download
destination; disable the tab display; hold the analog stick while HOLD is on; **enable Flash
Player**; disable L/R back and forward.

So in an application-launched browser, Flash, tabs, the pointer and L/R navigation may all
be absent. An application can also supply credentials for automatic HTTP authentication
(section 12).

## 12. Networking

### 12.1 HTTP [Guide p.6-7]

- HTTP/1.0 and 1.1. Methods GET, POST, HEAD. Redirects, keep-alive, cookies, cache,
  authentication.
- Schemes `http` and `https`. `file` works for Memory Stick content but Sony does not
  guarantee it [p.8].
- Fixed timeouts: connect 60 s, send 60 s, receive 120 s [p.50].

### 12.2 Cache [Guide p.7]

- Default 512 KB; the user may choose off, 1024 KB or 2048 KB.
- It exists only while the browser is running and is erased on exit. The user can also erase
  it. [Firmware] It is a block of RAM, not a disk cache.
- `<meta>` cache directives are ignored. Send the response header
  `Cache-Control: no-cache`.

### 12.3 Cookies [Guide p.6-7]

`Expires`, `Path`, `Domain`, `Secure`. At most 20 per domain, 4 KB each. Saving depends on
the user's setting and the launching application.

### 12.4 Authentication [Guide p.7-8, 22-23]

- Basic and Digest, for sites and proxies. Entered credentials are saved per URL and
  refilled automatically until the user deletes them.
- **Automatic HTTP authentication:** a launching application can provide credentials, and
  the page opens with no prompt, if the server's realm begins with the string the
  application gave, the URL begins with the given URL, and the method matches. With no
  string given, the realm default is `Auto-HTTP-Auth/1.0`.

### 12.5 TLS

- The guide claims SSL 3.0 [p.9]. [Firmware] The system's HTTP library uses TLS 1.0 or
  SSL 3.0, and no sign of Server Name Indication was found.
- Built-in root certificates [p.9] come from VeriSign, RSA, GeoTrust, Entrust, ValiCert,
  CyberTrust/Baltimore/GTE, GlobalSign, Thawte (2.70+) and Comodo/AddTrust/UTN (5.00). They
  date from that era; in one firmware's certificate list, 31 of 48 were still unexpired
  [Firmware].
- **Consequence:** an unmodified PSP cannot open most current HTTPS sites. Host pages for
  unmodified consoles over plain HTTP.
- A custom-firmware plug-in adds TLS 1.2 and 1.3 with certificate checking:
  <https://github.com/pierrelouys/psp_netfront_tls> [Device].

### 12.6 Limits found in the system's HTTP library

- Response headers longer than 5,000 bytes in total make the request fail. The browser shows
  error 80431066 [Firmware; Device]. Modern sites with long security headers exceed this.
  The TLS plug-in above raises the limit to 12 KB.
- [Firmware] The browser removes `Accept-Encoding` from its requests and has no gzip
  decoding, so **pages arrive uncompressed**. Do not force compression from the server.

## 13. Downloads, uploads and installing content

### 13.1 What is displayed and what is saved [Guide p.19]

**Displayed:** `text/html`, `text/plain`, `image/gif`, `image/png`, `image/jpeg`, and content
for an enabled plug-in (by extension: html, htm, txt, gif, png, jpg, jpeg). Everything else
is offered as a download.

The destination is chosen from the MIME type and the extension (taken from
`Content-Disposition`, 2.60+, or the URL):

| Content | Folder | From |
|---|---|---|
| jpg, jpeg, gif, png, bmp, tif, tiff | `/PICTURE` (earlier: `/PSP/PHOTO`) | 2.80 |
| `audio/*`, mp3, wav, wma, aa3, m4a, 3gp | `/MUSIC` (earlier: `/PSP/MUSIC`) | 2.80 |
| `video/*`, mp4, m4v, avi | `/VIDEO` | 2.80 (avi 3.00) |
| Sony video types `video/vnd.sony.mp4-*` | `/MP_ROOT/...` | 2.00 / 3.00 |
| themes (`ptf`, `application/x-psp-theme`) | `/PSP/THEME` | 3.70 |
| golf-guide data (`sbk`, `sb2`, related types) | `/MSSSJ/GUIDE`, `/MSSSJ/PE...` | 3.70 |
| radio players (`prs`), radio skins | `/PSP/RADIOPLAYER` | 3.80 |
| `opml` (RSS channel lists) | `/PSP/RSSCH/IMPORT` | 3.80 |
| anything else | `/PSP/COMMON` | |

The user can usually rename the file and pick among download folders.

### 13.2 Uploads [Guide p.22]

A file input's picker offers only: `/DCIM`, `/PICTURE`, `/PSP/PHOTO`, `/PSP/SCREENSHOT`,
`/PSP/COMMON`, `/MSSSJ/GUIDE`, `/VIDEO/CHOTTO_SHOT`, `/VIDEO/GO_EDIT`. A path typed by hand
is not restricted in the same way.

### 13.3 XPD: installing a game folder from a link

XPD is not in the guide. The browser hands `.xpd` files to the firmware's download helper,
`dd_helper` [Firmware]. A template that has been published on a live site:

    [Info]
    EID=gdp#
    Desc=Name shown to the user
    Size=<total size in KB>
    Code=FOLDERNAME
    AName=EBOOT.PBP
    FName=data.zip
    NPage=https://example.com/done.htm

    [File]
    A=https://example.com/EBOOT.PBP
    C=https://example.com/data.zip

The files are saved under `PSP/GAME/FOLDERNAME/`. CRLF line endings were used. The roles of
`A`/`AName` and `C`/`FName` here follow a working third-party package; an earlier static
reading of `dd_helper` suggested the opposite roles, so verify with your own files. Other
keys seen in the module: `RPage`, `DName`, `Category`. **Nothing is unpacked** [Firmware];
to install a folder tree, ship a small extractor program as the EBOOT with a zip beside it.

## 14. Memory

- The **content heap** holds what pages need. It is shared by all tabs and by the system,
  and its size depends on how the browser was started. Read it with
  `pspext.sysGetTotalHeapSize()`.
- Costs: images, width x height x 4 bytes while being displayed; Flash, about three times
  the file size; plus the cache.
- When memory is short, images are replaced by a mark.
- A very long Wikipedia article (about 2.4 MB of response) ran out of memory on a PSP-1000
  [Device].
- To save memory: smaller images, Conserve Memory on, cache off, fewer tabs.

## 15. JavaScript and animation performance

The only measurements so far are from one page on one PSP-1000, one run each [Device]. Use
them as orders of magnitude.

| Operation on a moderately busy page | Approximate cost or rate |
|---|---|
| Timer loop with a static page and no GIFs or Flash | about 17 ms per tick for a 10 ms timeout |
| Moving one absolutely positioned element | adds roughly 110 to 125 ms per step: about 5 to 8 steps per second |
| Moving six elements | about 4 steps per second on the full page |
| Showing and hiding instead of moving | about the same as moving |
| Three animated GIFs on screen, nothing scripted | timer interval rose from about 21 ms to 60 ms |
| Two text marquees, one small Flash movie | little effect on script timing |

What follows:

- Script suits **discrete reactions** (button press, periodic update). It does not give
  smooth motion by moving elements.
- For continuous motion use `MARQUEE`, a GIF, image swapping at a modest rate (Sony used
  200 ms per frame), or Flash.
- Compute positions from the clock, so a slow device skips rather than slows down.
- Pure computation speed (arithmetic, strings, arrays) has **not been measured**.

### Benchmarks worth running

| Benchmark | Measures | Caveat [Inference] |
|---|---|---|
| SunSpider (<https://github.com/WebKit/WebKit/blob/main/Websites/webkit.org/perf/sunspider/sunspider.html>) | pure JavaScript, many small tests | written for desktop browsers; may need tests run one at a time to fit in memory and avoid script time limits |
| V8 benchmark suite (<https://chromium.googlesource.com/v8/v8/+/3c6783109ce9167345ebcf5858e794b3a913b9ef/benchmarks/run.html>) | heavier computation and object allocation | memory-hungry tests may fail on a PSP |
| Small single-purpose pages | DOM and drawing, which the two above skip | one operation per page: `style.left`, `visibility`, `nodeValue`, image `src` swap, `document.write` of N rows |

Record model, firmware, display mode, cache setting and clock speed; repeat at least three
times; report the spread. Script timing does not show how often the screen is redrawn, so
judge GIF and Flash frame rates by filming the screen.

## 16. Differences from a current browser

| On a current browser | On the PSP |
|---|---|
| Responsive viewport of any size | Fixed 480 x 272; larger pages scroll with no scroll bars |
| Touch or mouse and keyboard | Analog-stick pointer, buttons, on-screen keyboard |
| Flexbox, grid | Tables, absolute positioning; no `position: relative` |
| CSS effects and animation | None of CSS3 (inferred); use images, `MARQUEE`, GIF, Flash |
| `createElement`, `appendChild` | Unsupported; pre-build elements or `document.write` |
| `textContent`, `innerHTML` | `firstChild.nodeValue`; `innerHTML` only edits a first text node, as plain text |
| `addEventListener` | Handler attributes and properties |
| `fetch`, `XMLHttpRequest` | Neither; no `XMLHttpRequest` in the firmware |
| ES2015 and later | ECMAScript 3 |
| `<video>`, `<audio>`, `<canvas>`, SVG | Not listed; Flash 6 for animation and sound |
| Flash is gone | Flash 6 is built in |
| TLS 1.2/1.3 | SSL 3.0 / TLS 1.0 without modification |
| gzip, br | Uncompressed |
| Web fonts, any size | Built-in fonts in five sizes |
| Persistent disk cache | RAM cache, erased on exit |

## 17. Open questions

Tests to run on a console:

1. Do `:hover` and `:focus` style changes appear?
2. Does `display: -wap-marquee` scroll?
3. Do `window.scrollTo` and `scrollBy` move the page, and how smoothly?
4. Does an error from a stubbed method stop the script, and can `try`/`catch` catch it?
5. Which of image `src`, hidden `IFRAME` and `<script>` `src` changes can fetch new data?
6. Does CSS `height` work, despite being listed as unsupported?
7. Does `BGSOUND` play anything, and which audio formats?
8. Which media type matches, `screen` or `handheld`?
9. Do `onkeydown` and `onkeypress` fire for the buttons or only for typed text?

Not yet traced in the firmware:

1. What makes moving an element so slow.
2. How Smart fit rewrites a page.
3. Which style properties affect drawing when set from script.
4. Limits on script run time, page size and table nesting.
5. The content heap size on each model and launch mode.
