/* Kit UI BNP - the scenes of the Seasonal theme (0.15.0): bnp-ui-picture.
   The icons, grounds and particles drawn in the header of a season, from the review of Claude Design
   (design_handoff_bnp_ui_seasonal, 30/10/2026, its data as it is). theme.js loads this file next to itself when the
   Seasonal theme is on, and draws with it in .appbar-scene and .appbar-ground; nothing else reads it.
   The colours written here are the decor of a scene: they are not roles and never leave the scene (the audit reads this
   file as a picture, bnp-ui-picture above). The header, its text, the chip and the badge take their colours from the
   tokens of the season (tokens.css), checked for contrast by the tests of the kit.
   The icons are Tabler Icons 3.19.0 (MIT licence, Copyright (c) 2020-2024 Paweł Kuna, see seasons-LICENSE.txt), written in as their
   SVG nodes: nothing is read from the internet. [fill, node...]: fill 1 for a filled icon; a node is [tag, d] for a path,
   or [tag, attributes]. */
(function () {
  "use strict";
  var ICONS = {
    "apple": [0,["path","M4 11.319c0 3.102 .444 5.319 2.222 7.978c1.351 1.797 3.156 2.247 5.08 .988c.426 -.268 .97 -.268 1.397 0c1.923 1.26 3.728 .809 5.079 -.988c1.778 -2.66 2.222 -4.876 2.222 -7.977c0 -2.661 -1.99 -5.32 -4.444 -5.32c-1.267 0 -2.41 .693 -3.22 1.44a.5 .5 0 0 1 -.672 0c-.809 -.746 -1.953 -1.44 -3.22 -1.44c-2.454 0 -4.444 2.66 -4.444 5.319"],["path","M7 12c0 -1.47 .454 -2.34 1.5 -3"],["path","M12 7c0 -1.2 .867 -4 3 -4"]],
    "backpack": [0,["path","M5 18v-6a6 6 0 0 1 6 -6h2a6 6 0 0 1 6 6v6a3 3 0 0 1 -3 3h-8a3 3 0 0 1 -3 -3z"],["path","M10 6v-1a2 2 0 1 1 4 0v1"],["path","M9 21v-4a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2v4"],["path","M11 10h2"]],
    "ball-tennis": [0,["path","M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0"],["path","M6 5.3a9 9 0 0 1 0 13.4"],["path","M18 5.3a9 9 0 0 0 0 13.4"]],
    "balloon": [0,["path","M14 8a2 2 0 0 0 -2 -2"],["path","M6 8a6 6 0 1 1 12 0c0 4.97 -2.686 9 -6 9s-6 -4.03 -6 -9"],["path","M12 17v1a2 2 0 0 1 -2 2h-3a2 2 0 0 0 -2 2"]],
    "bat": [0,["path","M17 16c.74 -2.286 2.778 -3.762 5 -3c-.173 -2.595 .13 -5.314 -2 -7.5c-1.708 2.648 -3.358 2.557 -5 2.5v-4l-3 2l-3 -2v4c-1.642 .057 -3.292 .148 -5 -2.5c-2.13 2.186 -1.827 4.905 -2 7.5c2.222 -.762 4.26 .714 5 3c2.593 0 3.889 .952 5 4c1.111 -3.048 2.407 -4 5 -4z"],["path","M9 8a3 3 0 0 0 6 0"]],
    "bike": [0,["path","M5 18m-3 0a3 3 0 1 0 6 0a3 3 0 1 0 -6 0"],["path","M19 18m-3 0a3 3 0 1 0 6 0a3 3 0 1 0 -6 0"],["path","M12 19l0 -4l-3 -3l5 -4l2 3l3 0"],["path","M17 5m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"]],
    "bus": [0,["path","M6 17m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"],["path","M18 17m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"],["path","M4 17h-2v-11a1 1 0 0 1 1 -1h14a5 7 0 0 1 5 7v5h-2m-4 0h-8"],["path","M16 5l1.5 7l4.5 0"],["path","M2 10l15 0"],["path","M7 5l0 5"],["path","M12 5l0 5"]],
    "butterfly": [0,["path","M12 18.176a3 3 0 1 1 -4.953 -2.449l-.025 .023a4.502 4.502 0 0 1 1.483 -8.75c1.414 0 2.675 .652 3.5 1.671a4.5 4.5 0 1 1 4.983 7.079a3 3 0 1 1 -4.983 2.25z"],["path","M12 19v-10"],["path","M9 3l3 2l3 -2"]],
    "candle": [0,["path","M9 21h6v-9a1 1 0 0 0 -1 -1h-4a1 1 0 0 0 -1 1v9z"],["path","M12 3l1.465 1.638a2 2 0 1 1 -3.015 .099l1.55 -1.737z"]],
    "carrot": [0,["path","M3 21s9.834 -3.489 12.684 -6.34a4.487 4.487 0 0 0 0 -6.344a4.483 4.483 0 0 0 -6.342 0c-2.86 2.861 -6.347 12.689 -6.347 12.689z"],["path","M9 13l-1.5 -1.5"],["path","M16 14l-2 -2"],["path","M22 8s-1.14 -2 -3 -2c-1.406 0 -3 2 -3 2s1.14 2 3 2s3 -2 3 -2z"],["path","M16 2s-2 1.14 -2 3s2 3 2 3s2 -1.577 2 -3c0 -1.86 -2 -3 -2 -3z"]],
    "chef-hat": [0,["path","M12 3c1.918 0 3.52 1.35 3.91 3.151a4 4 0 0 1 2.09 7.723l0 7.126h-12v-7.126a4 4 0 1 1 2.092 -7.723a4 4 0 0 1 3.908 -3.151z"],["path","M6.161 17.009l11.839 -.009"]],
    "cherry": [0,["path","M7.5 16.5m-3.5 0a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0"],["path","M17 18m-3 0a3 3 0 1 0 6 0a3 3 0 1 0 -6 0"],["path","M9 13c.366 -2 1.866 -3.873 4.5 -5.6"],["path","M17 15c-1.333 -2.333 -2.333 -5.333 -1 -9"],["path","M5 6c3.667 -2.667 7.333 -2.667 11 0c-3.667 2.667 -7.333 2.667 -11 0"]],
    "christmas-ball": [0,["path","M12 13m-8 0a8 8 0 1 0 16 0a8 8 0 1 0 -16 0"],["path","M11 5l1 -2l1 2"],["path","M4.512 10.161c2.496 -1.105 4.992 -.825 7.488 .839c2.627 1.752 5.255 1.97 7.882 .653"],["path","M4.315 15.252c2.561 -1.21 5.123 -.96 7.685 .748c2.293 1.528 4.585 1.889 6.878 1.081"]],
    "christmas-tree": [0,["path","M12 3l4 4l-2 1l4 4l-3 1l4 4h-14l4 -4l-3 -1l4 -4l-2 -1z"],["path","M14 17v3a1 1 0 0 1 -1 1h-2a1 1 0 0 1 -1 -1v-3"]],
    "clover": [0,["path","M12 10l-3.397 -3.44a2.104 2.104 0 0 1 0 -2.95a2.04 2.04 0 0 1 2.912 0l.485 .39l.485 -.39a2.04 2.04 0 0 1 2.912 0a2.104 2.104 0 0 1 0 2.95l-3.397 3.44z"],["path","M12 14l-3.397 3.44a2.104 2.104 0 0 0 0 2.95a2.04 2.04 0 0 0 2.912 0l.485 -.39l.485 .39a2.04 2.04 0 0 0 2.912 0a2.104 2.104 0 0 0 0 -2.95l-3.397 -3.44z"],["path","M14 12l3.44 -3.397a2.104 2.104 0 0 1 2.95 0a2.04 2.04 0 0 1 0 2.912l-.39 .485l.39 .485a2.04 2.04 0 0 1 0 2.912a2.104 2.104 0 0 1 -2.95 0l-3.44 -3.397z"],["path","M10 12l-3.44 -3.397a2.104 2.104 0 0 0 -2.95 0a2.04 2.04 0 0 0 0 2.912l.39 .485l-.39 .485a2.04 2.04 0 0 0 0 2.912a2.104 2.104 0 0 0 2.95 0l3.44 -3.397z"]],
    "confetti": [0,["path","M4 5h2"],["path","M5 4v2"],["path","M11.5 4l-.5 2"],["path","M18 5h2"],["path","M19 4v2"],["path","M15 9l-1 1"],["path","M18 13l2 -.5"],["path","M18 19h2"],["path","M19 18v2"],["path","M14 16.518l-6.518 -6.518l-4.39 9.58a1 1 0 0 0 1.329 1.329l9.579 -4.39z"]],
    "deer": [0,["path","M3 3c0 2 1 3 4 3c2 0 3 1 3 3"],["path","M21 3c0 2 -1 3 -4 3c-2 0 -3 .333 -3 3"],["path","M12 18c-1 0 -4 -3 -4 -6c0 -2 1.333 -3 4 -3s4 1 4 3c0 3 -3 6 -4 6"],["path","M15.185 14.889l.095 -.18a4 4 0 1 1 -6.56 0"],["path","M17 3c0 1.333 -.333 2.333 -1 3"],["path","M7 3c0 1.333 .333 2.333 1 3"],["path","M7 6c-2.667 .667 -4.333 1.667 -5 3"],["path","M17 6c2.667 .667 4.333 1.667 5 3"],["path","M8.5 10l-1.5 -1"],["path","M15.5 10l1.5 -1"],["path","M12 15h.01"]],
    "egg": [0,["path","M19 14.083c0 4.154 -2.966 6.74 -7 6.917c-4.2 0 -7 -2.763 -7 -6.917c0 -5.538 3.5 -11.09 7 -11.083c3.5 .007 7 5.545 7 11.083z"]],
    "egg-filled": [1,["path","M12.002 2c-4.173 -.008 -8.002 6.058 -8.002 12.083c0 4.708 3.25 7.917 8 7.917c4.727 -.206 8 -3.328 8 -7.917c0 -6.02 -3.825 -12.075 -7.998 -12.083z"]],
    "fish": [0,["path","M16.69 7.44a6.973 6.973 0 0 0 -1.69 4.56c0 1.747 .64 3.345 1.699 4.571"],["path","M2 9.504c7.715 8.647 14.75 10.265 20 2.498c-5.25 -7.761 -12.285 -6.142 -20 2.504"],["path","M18 11v.01"],["path","M11.5 10.5c-.667 1 -.667 2 0 3"]],
    "flag": [0,["path","M5 5a5 5 0 0 1 7 0a5 5 0 0 0 7 0v9a5 5 0 0 1 -7 0a5 5 0 0 0 -7 0v-9z"],["path","M5 21v-7"]],
    "flag-3": [0,["path","M5 14h14l-4.5 -4.5l4.5 -4.5h-14v16"]],
    "flower": [0,["path","M12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0 -6 0"],["path","M12 2a3 3 0 0 1 3 3c0 .562 -.259 1.442 -.776 2.64l-.724 1.36l1.76 -1.893c.499 -.6 .922 -1 1.27 -1.205a2.968 2.968 0 0 1 4.07 1.099a3.011 3.011 0 0 1 -1.09 4.098c-.374 .217 -.99 .396 -1.846 .535l-2.664 .366l2.4 .326c1 .145 1.698 .337 2.11 .576a3.011 3.011 0 0 1 1.09 4.098a2.968 2.968 0 0 1 -4.07 1.098c-.348 -.202 -.771 -.604 -1.27 -1.205l-1.76 -1.893l.724 1.36c.516 1.199 .776 2.079 .776 2.64a3 3 0 0 1 -6 0c0 -.562 .259 -1.442 .776 -2.64l.724 -1.36l-1.76 1.893c-.499 .601 -.922 1 -1.27 1.205a2.968 2.968 0 0 1 -4.07 -1.098a3.011 3.011 0 0 1 1.09 -4.098c.374 -.218 .99 -.396 1.846 -.536l2.664 -.366l-2.4 -.325c-1 -.145 -1.698 -.337 -2.11 -.576a3.011 3.011 0 0 1 -1.09 -4.099a2.968 2.968 0 0 1 4.07 -1.099c.348 .203 .771 .604 1.27 1.205l1.76 1.894c-1 -2.292 -1.5 -3.625 -1.5 -4a3 3 0 0 1 3 -3z"]],
    "ghost-2": [0,["path","M10 9h.01"],["path","M14 9h.01"],["path","M12 3a7 7 0 0 1 7 7v1l1 0a2 2 0 1 1 0 4l-1 0v3l2 3h-10a6 6 0 0 1 -6 -5.775l0 -.226l-1 0a2 2 0 0 1 0 -4l1 0v-1a7 7 0 0 1 7 -7z"],["path","M11 14h2a1 1 0 0 0 -2 0z"]],
    "gift": [0,["path","M3 8m0 1a1 1 0 0 1 1 -1h16a1 1 0 0 1 1 1v2a1 1 0 0 1 -1 1h-16a1 1 0 0 1 -1 -1z"],["path","M12 8l0 13"],["path","M19 12v7a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-7"],["path","M7.5 8a2.5 2.5 0 0 1 0 -5a4.8 8 0 0 1 4.5 5a4.8 8 0 0 1 4.5 -5a2.5 2.5 0 0 1 0 5"]],
    "glass-champagne": [0,["path","M9 21h6"],["path","M12 16v5"],["path","M12 5m-4 0a4 2 0 1 0 8 0a4 2 0 1 0 -8 0"],["path","M8 5c0 6.075 1.79 11 4 11s4 -4.925 4 -11"]],
    "headphones": [0,["path","M4 13m0 2a2 2 0 0 1 2 -2h1a2 2 0 0 1 2 2v3a2 2 0 0 1 -2 2h-1a2 2 0 0 1 -2 -2z"],["path","M15 13m0 2a2 2 0 0 1 2 -2h1a2 2 0 0 1 2 2v3a2 2 0 0 1 -2 2h-1a2 2 0 0 1 -2 -2z"],["path","M4 15v-3a8 8 0 0 1 16 0v3"]],
    "heart-filled": [1,["path","M6.979 3.074a6 6 0 0 1 4.988 1.425l.037 .033l.034 -.03a6 6 0 0 1 4.733 -1.44l.246 .036a6 6 0 0 1 3.364 10.008l-.18 .185l-.048 .041l-7.45 7.379a1 1 0 0 1 -1.313 .082l-.094 -.082l-7.493 -7.422a6 6 0 0 1 3.176 -10.215z"]],
    "heartbeat": [0,["path","M19.5 13.572l-7.5 7.428l-2.896 -2.868m-6.117 -8.104a5 5 0 0 1 9.013 -3.022a5 5 0 1 1 7.5 6.572"],["path","M3 13h2l2 3l2 -6l1 3h3"]],
    "ice-cream": [0,["path","M12 21.5v-4.5"],["path","M8 17h8v-10a4 4 0 1 0 -8 0v10z"],["path","M8 10.5l8 -3.5"],["path","M8 14.5l8 -3.5"]],
    "microphone-2": [0,["path","M15 12.9a5 5 0 1 0 -3.902 -3.9"],["path","M15 12.9l-3.902 -3.899l-7.513 8.584a2 2 0 1 0 2.827 2.83l8.588 -7.515z"]],
    "mountain": [0,["path","M3 20h18l-6.921 -14.612a2.3 2.3 0 0 0 -4.158 0l-6.921 14.612z"],["path","M7.5 11l2 2.5l2.5 -2.5l2 3l2.5 -2"]],
    "moustache": [0,["path","M15 9a3 3 0 0 1 2.599 1.5h0c.933 1.333 2.133 1.556 3.126 1.556l.291 0l.77 -.044l.213 0c-.963 1.926 -3.163 2.925 -6.6 3l-.4 0l-.165 0a3 3 0 0 1 .165 -6z"],["path","M9 9a3 3 0 0 0 -2.599 1.5h0c-.933 1.333 -2.133 1.556 -3.126 1.556l-.291 0l-.77 -.044l-.213 0c.963 1.926 3.163 2.925 6.6 3l.4 0l.165 0a3 3 0 0 0 -.165 -6z"]],
    "mug": [0,["path","M4.083 5h10.834a1.08 1.08 0 0 1 1.083 1.077v8.615c0 2.38 -1.94 4.308 -4.333 4.308h-4.334c-2.393 0 -4.333 -1.929 -4.333 -4.308v-8.615a1.08 1.08 0 0 1 1.083 -1.077"],["path","M16 8h2.5c1.38 0 2.5 1.045 2.5 2.333v2.334c0 1.288 -1.12 2.333 -2.5 2.333h-2.5"]],
    "music": [0,["path","M3 17a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"],["path","M13 17a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"],["path","M9 17v-13h10v13"],["path","M9 8h10"]],
    "music-heart": [0,["path","M3 17a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"],["path","M9 17v-13h10v7"],["path","M9 8h10"],["path","M18 22l3.35 -3.284a2.143 2.143 0 0 0 .005 -3.071a2.242 2.242 0 0 0 -3.129 -.006l-.224 .22l-.223 -.22a2.242 2.242 0 0 0 -3.128 -.006a2.143 2.143 0 0 0 -.006 3.071l3.355 3.296z"]],
    "pencil": [0,["path","M4 20h4l10.5 -10.5a2.828 2.828 0 1 0 -4 -4l-10.5 10.5v4"],["path","M13.5 6.5l4 4"]],
    "plane": [0,["path","M16 10h4a2 2 0 0 1 0 4h-4l-4 7h-3l2 -7h-4l-2 2h-3l2 -4l-2 -4h3l2 2h4l-2 -7h3z"]],
    "plant-2": [0,["path","M2 9a10 10 0 1 0 20 0"],["path","M12 19a10 10 0 0 1 10 -10"],["path","M2 9a10 10 0 0 1 10 10"],["path","M12 4a9.7 9.7 0 0 1 2.99 7.5"],["path","M9.01 11.5a9.7 9.7 0 0 1 2.99 -7.5"]],
    "pumpkin-scary": [0,["path","M9 15l1.5 1l1.5 -1l1.5 1l1.5 -1"],["path","M10 11h.01"],["path","M14 11h.01"],["path","M17 6.082c2.609 .588 3.627 4.162 2.723 7.983c-.903 3.82 -2.75 6.44 -5.359 5.853a3.355 3.355 0 0 1 -.774 -.279a3.728 3.728 0 0 1 -1.59 .361c-.556 0 -1.09 -.127 -1.59 -.362a3.296 3.296 0 0 1 -.774 .28c-2.609 .588 -4.456 -2.033 -5.36 -5.853c-.903 -3.82 .115 -7.395 2.724 -7.983c1.085 -.244 1.575 .066 2.585 .787c.716 -.554 1.54 -.869 2.415 -.869c.876 0 1.699 .315 2.415 .87c1.01 -.722 1.5 -1.032 2.585 -.788z"],["path","M12 6c0 -1.226 .693 -2.346 1.789 -2.894l.211 -.106"]],
    "ribbon-health": [0,["path","M7 21s9.286 -9.841 9.286 -13.841a3.864 3.864 0 0 0 -1.182 -3.008a4.13 4.13 0 0 0 -3.104 -1.144a4.13 4.13 0 0 0 -3.104 1.143a3.864 3.864 0 0 0 -1.182 3.01c0 4 9.286 13.84 9.286 13.84"]],
    "ruler-2": [0,["path","M17 3l4 4l-14 14l-4 -4z"],["path","M16 7l-1.5 -1.5"],["path","M13 10l-1.5 -1.5"],["path","M10 13l-1.5 -1.5"],["path","M7 16l-1.5 -1.5"]],
    "run": [0,["path","M13 4m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"],["path","M4 17l5 1l.75 -1.5"],["path","M15 21l0 -4l-4 -3l1 -6"],["path","M7 12l0 -3l5 -1l3 3l3 1"]],
    "sailboat": [0,["path","M2 20a2.4 2.4 0 0 0 2 1a2.4 2.4 0 0 0 2 -1a2.4 2.4 0 0 1 2 -1a2.4 2.4 0 0 1 2 1a2.4 2.4 0 0 0 2 1a2.4 2.4 0 0 0 2 -1a2.4 2.4 0 0 1 2 -1a2.4 2.4 0 0 1 2 1a2.4 2.4 0 0 0 2 1a2.4 2.4 0 0 0 2 -1"],["path","M4 18l-1 -3h18l-1 3"],["path","M11 12h7l-7 -9v9"],["path","M8 7l-2 5"]],
    "send": [0,["path","M10 14l11 -11"],["path","M21 3l-6.5 18a.55 .55 0 0 1 -1 0l-3.5 -7l-7 -3.5a.55 .55 0 0 1 0 -1l18 -6.5"]],
    "ski-jumping": [0,["path","M11 3a1 1 0 1 0 2 0a1 1 0 0 0 -2 0"],["path","M17 17.5l-5 -4.5v-6l5 4"],["path","M7 17.5l5 -4.5"],["path","M15.103 21.58l6.762 -14.502a2 2 0 0 0 -.968 -2.657"],["path","M8.897 21.58l-6.762 -14.503a2 2 0 0 1 .968 -2.657"],["path","M7 11l5 -4"]],
    "snowboarding": [0,["path","M15 3a1 1 0 1 0 2 0a1 1 0 0 0 -2 0"],["path","M7 19l4 -2.5l-.5 -1.5"],["path","M16 21l-1 -6l-4.5 -3l3.5 -6"],["path","M7 9l1.5 -3h5.5l2 4l3 1"],["path","M3 17c.399 1.154 .899 1.805 1.5 1.951c6 1.464 10.772 2.262 13.5 2.927c1.333 .325 2.333 0 3 -.976"]],
    "snowflake": [0,["path","M10 4l2 1l2 -1"],["path","M12 2v6.5l3 1.72"],["path","M17.928 6.268l.134 2.232l1.866 1.232"],["path","M20.66 7l-5.629 3.25l.01 3.458"],["path","M19.928 14.268l-1.866 1.232l-.134 2.232"],["path","M20.66 17l-5.629 -3.25l-2.99 1.738"],["path","M14 20l-2 -1l-2 1"],["path","M12 22v-6.5l-3 -1.72"],["path","M6.072 17.732l-.134 -2.232l-1.866 -1.232"],["path","M3.34 17l5.629 -3.25l-.01 -3.458"],["path","M4.072 9.732l1.866 -1.232l.134 -2.232"],["path","M3.34 7l5.629 3.25l2.99 -1.738"]],
    "snowman": [0,["path","M12 3a4 4 0 0 1 2.906 6.75a6 6 0 1 1 -5.81 0a4 4 0 0 1 2.904 -6.75z"],["path","M17.5 11.5l2.5 -1.5"],["path","M6.5 11.5l-2.5 -1.5"],["path","M12 13h.01"],["path","M12 16h.01"]],
    "sparkles": [0,["path","M16 18a2 2 0 0 1 2 2a2 2 0 0 1 2 -2a2 2 0 0 1 -2 -2a2 2 0 0 1 -2 2zm0 -12a2 2 0 0 1 2 2a2 2 0 0 1 2 -2a2 2 0 0 1 -2 -2a2 2 0 0 1 -2 2zm-7 12a6 6 0 0 1 6 -6a6 6 0 0 1 -6 -6a6 6 0 0 1 -6 6a6 6 0 0 1 6 6z"]],
    "spider": [0,["path","M5 4v2l5 5"],["path","M2.5 9.5l1.5 1.5h6"],["path","M4 19v-2l6 -6"],["path","M19 4v2l-5 5"],["path","M21.5 9.5l-1.5 1.5h-6"],["path","M20 19v-2l-6 -6"],["path","M12 15m-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"],["path","M12 9m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"]],
    "sun": [0,["path","M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"],["path","M3 12h1m8 -9v1m8 8h1m-9 8v1m-6.4 -15.4l.7 .7m12.1 -.7l-.7 .7m0 11.4l.7 .7m-12.1 -.7l-.7 .7"]],
    "sun-high": [0,["path","M14.828 14.828a4 4 0 1 0 -5.656 -5.656a4 4 0 0 0 5.656 5.656z"],["path","M6.343 17.657l-1.414 1.414"],["path","M6.343 6.343l-1.414 -1.414"],["path","M17.657 6.343l1.414 -1.414"],["path","M17.657 17.657l1.414 1.414"],["path","M4 12h-2"],["path","M12 4v-2"],["path","M20 12h2"],["path","M12 20v2"]],
    "sunglasses": [0,["path","M8 4h-2l-3 10"],["path","M16 4h2l3 10"],["path","M10 16h4"],["path","M21 16.5a3.5 3.5 0 0 1 -7 0v-2.5h7v2.5"],["path","M10 16.5a3.5 3.5 0 0 1 -7 0v-2.5h7v2.5"],["path","M4 14l4.5 4.5"],["path","M15 14l4.5 4.5"]],
    "trees": [0,["path","M16 5l3 3l-2 1l4 4l-3 1l4 4h-9"],["path","M15 21l0 -3"],["path","M8 13l-2 -2"],["path","M8 12l2 -2"],["path","M8 21v-13"],["path","M5.824 16a3 3 0 0 1 -2.743 -3.69a3 3 0 0 1 .304 -4.833a3 3 0 0 1 4.615 -3.707a3 3 0 0 1 4.614 3.707a3 3 0 0 1 .305 4.833a3 3 0 0 1 -2.919 3.695h-4z"]],
    "trophy": [0,["path","M8 21l8 0"],["path","M12 17l0 4"],["path","M7 4l10 0"],["path","M17 4v8a5 5 0 0 1 -10 0v-8"],["path","M5 9m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"],["path","M19 9m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"]],
    "vinyl": [0,["path","M16 3.937a9 9 0 1 0 5 8.063"],["path","M12 12m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"],["path","M20 4m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"],["path","M20 4l-3.5 10l-2.5 2"]]
  };
  var SNOW = "radial-gradient(circle at 50% 100%, #FFFFFF 62%, transparent 64%) 0 100%/36px 22px repeat-x, linear-gradient(#FFFFFF, #FFFFFF) 0 100%/100% 4px no-repeat";
  var GRASS = "radial-gradient(ellipse 30px 11px at 50% 100%, #7BC47F 96%, transparent 100%) 0 100%/48px 14px repeat-x, radial-gradient(ellipse 22px 8px at 50% 100%, #5DAA62 96%, transparent 100%) 24px 100%/48px 14px repeat-x, linear-gradient(#7BC47F, #7BC47F) 0 100%/100% 3px no-repeat";
  /* The scene of each season: grounds (snow, hills, a town, a road, waves; h in px, left when it stays in the scene),
     particles (falling, rising or twinkling) and actors (an icon or a shape, and how it moves). */
  var FX = {
    "rentree": {"grounds":[{"h":6,"bg":"linear-gradient(#B07A45, #7A5230)"}],"actors":[{"icon":"send","color":"#FFFFFF","size":20,"mode":"cross","left":52,"top":8,"dur":8},{"icon":"bus","color":"#F2C14E","size":22,"mode":"cross","left":66,"top":28,"dur":12,"delay":-5},{"icon":"pencil","color":"#F2C14E","size":22,"mode":"float","left":60,"top":10,"rot":-30},{"icon":"apple","color":"#FF6B6B","size":26,"mode":"float","left":76,"top":12,"delay":-1},{"icon":"ruler-2","color":"#9FD0F0","size":18,"mode":"float","left":84,"top":26,"rot":20,"delay":-2},{"icon":"backpack","color":"#FFFFFF","size":30,"mode":"float","left":69,"top":6,"delay":-1.5}]},
    "octobre-rose": {"particles":[{"kind":"icon","icons":["heart-filled"],"colors":["#FFFFFF","#FFD1E3","#F7B6D2"],"n":16,"size":[9,18],"mode":"rise"}],"actors":[{"icon":"ribbon-health","color":"#FFFFFF","size":34,"mode":"pulse","left":62,"top":10,"glow":"0 0 12px rgba(255,255,255,.7)"},{"icon":"balloon","color":"#FFD1E3","size":28,"mode":"float","left":76,"top":6},{"icon":"balloon","color":"#FFFFFF","size":20,"mode":"float","left":82,"top":18,"delay":-1.2}]},
    "halloween": {"grounds":[{"h":18,"bg":"#0B0512","clip":"polygon(0 100%, 0 70%, 8% 40%, 18% 62%, 30% 25%, 42% 66%, 55% 35%, 66% 70%, 78% 30%, 90% 60%, 100% 40%, 100% 100%)"}],"particles":[{"kind":"dot","colors":["#FFB347","#C9A8F0"],"n":10,"size":[2,3],"mode":"twinkle"}],"actors":[{"icon":"bat","color":"#C9A8F0","size":22,"mode":"fly","top":6,"dur":7},{"icon":"bat","color":"#E9D8FF","size":16,"mode":"fly","top":16,"dur":9,"delay":-4},{"icon":"bat","color":"#B57EDC","size":14,"mode":"fly","top":2,"dur":6,"delay":-2},{"icon":"ghost-2","color":"#F3EAFF","size":28,"mode":"float","left":66,"top":8,"glow":"0 0 10px rgba(243,234,255,.6)"},{"icon":"pumpkin-scary","color":"#FF7518","size":28,"mode":"pulse","left":58,"top":24,"glow":"0 0 12px #FF7518"},{"icon":"pumpkin-scary","color":"#FFA040","size":18,"mode":"pulse","left":74,"top":34,"delay":-1,"glow":"0 0 10px #FF7518"},{"icon":"spider","color":"#B57EDC","size":18,"mode":"swing","left":88,"top":2}]},
    "movember": {"particles":[{"kind":"icon","icons":["moustache"],"colors":["#D9A877","#F2F2F2","#A0703F"],"n":9,"size":[12,20],"mode":"rise"}],"actors":[{"icon":"moustache","color":"#D9A877","size":40,"mode":"wiggle","left":62,"top":6},{"icon":"heartbeat","color":"#FF6B6B","size":22,"mode":"pulse","left":76,"top":18,"glow":"0 0 10px rgba(255,107,107,.6)"},{"icon":"run","color":"#F2F2F2","size":20,"mode":"cross","top":30,"dur":9}]},
    "noel": {"grounds":[{"h":12,"bg":"SNOW"}],"particles":[{"kind":"dot","colors":["#FFFFFF"],"n":26,"size":[3,6],"mode":"fall"},{"kind":"icon","icons":["snowflake"],"colors":["#FFFFFF"],"n":5,"size":[10,14],"mode":"fall"}],"actors":[{"icon":"deer","color":"#F5D3A8","size":22,"mode":"fly","top":4,"dur":9},{"icon":"deer","color":"#F5D3A8","size":22,"mode":"fly","top":6,"dur":9,"delay":-0.5},{"icon":"gift","color":"#F5C542","size":18,"mode":"fly","top":8,"dur":9,"delay":-1.1},{"icon":"christmas-tree","color":"#7FD1A6","size":34,"mode":"pulse","left":60,"top":10,"glow":"0 0 10px rgba(127,209,166,.7)"},{"icon":"gift","color":"#F5C542","size":18,"mode":"float","left":67,"top":32},{"icon":"gift","color":"#FFFFFF","size":14,"mode":"float","left":70,"top":36,"delay":-1},{"icon":"christmas-ball","color":"#F5C542","size":18,"mode":"swing","left":80,"top":-2,"glow":"0 0 8px rgba(245,197,66,.8)"},{"icon":"christmas-ball","color":"#7FD1A6","size":14,"mode":"swing","left":85,"top":-2,"delay":-1}]},
    "nouvel-an": {"grounds":[{"h":20,"bg":"#050A1C","clip":"polygon(0 100%, 0 60%, 4% 60%, 4% 30%, 8% 30%, 8% 55%, 13% 55%, 13% 15%, 15% 15%, 15% 0, 16% 0, 16% 15%, 18% 15%, 18% 50%, 24% 50%, 24% 35%, 30% 35%, 30% 65%, 36% 65%, 36% 25%, 41% 25%, 41% 55%, 48% 55%, 48% 40%, 55% 40%, 55% 70%, 62% 70%, 62% 20%, 66% 20%, 66% 50%, 73% 50%, 73% 30%, 79% 30%, 79% 60%, 86% 60%, 86% 35%, 92% 35%, 92% 55%, 100% 55%, 100% 100%)"}],"particles":[{"kind":"confetti","colors":["#D4AF37","#F5E7C1","#FF6FB5","#7FE3FF"],"n":18,"size":[5,8],"mode":"fall"}],"actors":[{"shape":"firework","color":"#F5D36B","size":46,"mode":"burst","left":57,"top":-4,"dur":2.6},{"shape":"firework","color":"#FF6FB5","size":38,"mode":"burst","left":70,"top":2,"dur":2.6,"delay":-0.9},{"shape":"firework","color":"#7FE3FF","size":34,"mode":"burst","left":82,"top":-2,"dur":2.6,"delay":-1.7},{"icon":"glass-champagne","color":"#F5E7C1","size":22,"mode":"float","left":64,"top":26},{"icon":"sparkles","color":"#D4AF37","size":18,"mode":"twinkle","left":77,"top":26}]},
    "hiver": {"grounds":[{"h":12,"bg":"SNOW"}],"particles":[{"kind":"dot","colors":["#FFFFFF","#E3F2FD"],"n":28,"size":[2,6],"mode":"fall"},{"kind":"icon","icons":["snowflake"],"colors":["#FFFFFF"],"n":6,"size":[10,16],"mode":"fall"}],"actors":[{"icon":"snowman","color":"#FFFFFF","size":34,"mode":"float","left":62,"top":10},{"icon":"snowflake","color":"#CDE8FA","size":30,"mode":"spin","left":78,"top":6,"dur":10},{"icon":"mug","color":"#F5E1C8","size":18,"mode":"float","left":71,"top":32,"delay":-1}]},
    "ski": {"grounds":[{"h":34,"left":40,"bg":"#DDEBFA","clip":"polygon(0 100%, 8% 55%, 16% 70%, 28% 10%, 38% 50%, 48% 30%, 60% 75%, 72% 5%, 84% 45%, 92% 30%, 100% 55%, 100% 100%)"},{"h":22,"left":40,"bg":"#FFFFFF","clip":"polygon(0 0, 100% 75%, 100% 100%, 0 100%)"}],"particles":[{"kind":"dot","colors":["#FFFFFF"],"n":14,"size":[2,4],"mode":"fall"}],"actors":[{"icon":"ski-jumping","color":"#E63946","size":24,"mode":"slide","dur":5},{"icon":"snowboarding","color":"#0B2F6E","size":22,"mode":"slide","dur":6,"delay":-3},{"icon":"trees","color":"#1F6B45","size":20,"mode":"none","left":86,"top":32},{"icon":"trees","color":"#2E8B57","size":16,"mode":"none","left":52,"top":32}]},
    "printemps": {"grounds":[{"h":14,"left":40,"bg":"GRASS"}],"particles":[{"kind":"petal","colors":["#F29CB8","#FFC2D4","#E8578A"],"n":16,"size":[6,10],"mode":"fall"}],"actors":[{"icon":"butterfly","color":"#E8578A","size":22,"mode":"fly","top":6,"dur":10},{"icon":"butterfly","color":"#F2A33A","size":16,"mode":"fly","top":18,"dur":12,"delay":-6},{"icon":"flower","color":"#E8578A","size":22,"mode":"sway","left":60,"top":28},{"icon":"plant-2","color":"#3E8E4F","size":20,"mode":"sway","left":70,"top":30,"delay":-1},{"icon":"flower","color":"#F2A33A","size":18,"mode":"sway","left":80,"top":32,"delay":-0.5},{"icon":"cherry","color":"#C2185B","size":22,"mode":"swing","left":86,"top":0}]},
    "paques": {"grounds":[{"h":14,"left":40,"bg":"GRASS"}],"particles":[{"kind":"confetti","colors":["#B9A3E3","#9ED9C3","#FFB3C7"],"n":10,"size":[4,7],"mode":"fall"}],"actors":[{"icon":"egg-filled","color":"#B9A3E3","size":20,"mode":"arc","top":30,"dur":7,"hop":0.7},{"icon":"egg-filled","color":"#7CCFB0","size":16,"mode":"arc","top":34,"dur":7,"delay":-3.5,"hop":0.6},{"icon":"carrot","color":"#F28C28","size":24,"mode":"float","left":64,"top":8,"rot":30},{"icon":"egg-filled","color":"#FFB3C7","size":14,"mode":"none","left":76,"top":36},{"icon":"egg-filled","color":"#E0A100","size":14,"mode":"none","left":80,"top":38},{"icon":"clover","color":"#3FA37F","size":18,"mode":"sway","left":86,"top":32}]},
    "rg": {"grounds":[{"h":6,"left":40,"bg":"linear-gradient(90deg, rgba(255,255,255,.75) 0 1px, transparent 1px) 0 0/8px 100%, linear-gradient(#1E1E1E, #1E1E1E) 0 0/100% 1px no-repeat","clip":"none"}],"actors":[{"icon":"ball-tennis","color":"#D8F04A","size":24,"mode":"arc","top":26,"dur":4,"hop":0.9,"glow":"0 3px 3px rgba(0,0,0,.25)"},{"icon":"ball-tennis","color":"#E8FF6A","size":14,"mode":"arc","top":34,"dur":5,"delay":-2.5,"hop":0.7,"glow":"0 3px 3px rgba(0,0,0,.25)"},{"icon":"trophy","color":"#FFE08A","size":30,"mode":"pulse","left":80,"top":8,"glow":"0 0 12px rgba(255,224,138,.8)"},{"icon":"ball-tennis","color":"#D8F04A","size":16,"mode":"spin","left":68,"top":8,"dur":3}]},
    "ete": {"grounds":[{"h":12,"left":40,"bg":"radial-gradient(circle at 50% 0, transparent 9px, #7FD3F5 10px) 0 0/24px 12px repeat-x","anim":"season-ground 4s linear infinite"}],"actors":[{"icon":"sun-high","color":"#FFD000","size":34,"mode":"spin","left":84,"top":6,"dur":14,"glow":"0 0 14px rgba(255,208,0,.8)"},{"icon":"sailboat","color":"#FFFFFF","size":24,"mode":"cross","top":20,"dur":16},{"icon":"fish","color":"#FF8FA3","size":14,"mode":"jump","left":66,"top":38},{"icon":"fish","color":"#FFD166","size":12,"mode":"jump","left":74,"top":40,"delay":-0.8},{"icon":"ice-cream","color":"#FFE0EC","size":22,"mode":"float","left":58,"top":8},{"icon":"sunglasses","color":"#1A1A1A","size":20,"mode":"float","left":76,"top":6,"delay":-1}]},
    "chandeleur": {"particles":[{"kind":"dot","colors":["#FFFFFF","#FFF1D6"],"n":14,"size":[2,3],"mode":"fall"}],"actors":[{"shape":"crepe","size":30,"mode":"flip","left":58,"top":16,"hop":1.6},{"shape":"crepe","size":22,"mode":"flip","left":72,"top":22,"hop":1.9,"delay":-0.8},{"icon":"candle","color":"#FFE29A","size":24,"mode":"pulse","left":65,"top":12,"glow":"0 0 12px #FFC64D"},{"icon":"candle","color":"#FFE29A","size":18,"mode":"pulse","left":80,"top":20,"delay":-0.7,"glow":"0 0 10px #FFC64D"},{"icon":"chef-hat","color":"#FFFFFF","size":22,"mode":"float","left":86,"top":8},{"icon":"sparkles","color":"#FFE29A","size":14,"mode":"twinkle","left":52,"top":8}]},
    "fete-musique": {"particles":[{"kind":"icon","icons":["music","music-heart"],"colors":["#FF8FBF","#FFC93C","#3DDCFF","#C9A8FF"],"n":14,"size":[10,18],"mode":"rise"}],"actors":[{"shape":"bar","color":"#FF3D8B","size":20,"mode":"eq","left":46,"top":36,"delay":0,"hop":0.5},{"shape":"bar","color":"#FFC93C","size":20,"mode":"eq","left":48.6,"top":36,"delay":-0.23,"hop":0.64},{"shape":"bar","color":"#3DDCFF","size":20,"mode":"eq","left":51.2,"top":36,"delay":-0.46,"hop":0.78},{"shape":"bar","color":"#9D5CFF","size":20,"mode":"eq","left":53.8,"top":36,"delay":-0.6900000000000001,"hop":0.92},{"shape":"bar","color":"#FF3D8B","size":20,"mode":"eq","left":56.4,"top":36,"delay":-0.92,"hop":0.5},{"shape":"bar","color":"#FFC93C","size":20,"mode":"eq","left":59,"top":36,"delay":-1.1500000000000001,"hop":0.64},{"shape":"bar","color":"#3DDCFF","size":20,"mode":"eq","left":61.6,"top":36,"delay":-1.3800000000000001,"hop":0.78},{"shape":"bar","color":"#9D5CFF","size":20,"mode":"eq","left":64.2,"top":36,"delay":-1.61,"hop":0.92},{"shape":"bar","color":"#FF3D8B","size":20,"mode":"eq","left":66.8,"top":36,"delay":-1.84,"hop":0.5},{"shape":"bar","color":"#FFC93C","size":20,"mode":"eq","left":69.4,"top":36,"delay":-2.0700000000000003,"hop":0.64},{"icon":"vinyl","color":"#FFFFFF","size":30,"mode":"spin","left":84,"top":10,"dur":2.5},{"icon":"microphone-2","color":"#FFC93C","size":24,"mode":"swing","left":76,"top":4},{"icon":"headphones","color":"#3DDCFF","size":22,"mode":"pulse","left":72,"top":26,"glow":"0 0 10px rgba(61,220,255,.7)"}]},
    "14-juillet": {"grounds":[{"h":18,"bg":"#06143A","clip":"polygon(0 100%, 0 65%, 6% 65%, 6% 45%, 12% 45%, 12% 70%, 20% 70%, 20% 50%, 27% 50%, 27% 75%, 35% 75%, 35% 55%, 44% 55%, 44% 72%, 52% 72%, 52% 50%, 60% 50%, 60% 78%, 66% 78%, 68% 40%, 69% 0, 70% 0, 71% 40%, 73% 78%, 80% 78%, 80% 55%, 88% 55%, 88% 70%, 100% 70%, 100% 100%)"}],"particles":[{"kind":"confetti","colors":["#4D8CFF","#FFFFFF","#EF4135"],"n":14,"size":[4,7],"mode":"fall"}],"actors":[{"icon":"plane","color":"#FFFFFF","size":18,"mode":"glide","top":4,"dur":6,"rot":45,"trail":"#4D8CFF"},{"icon":"plane","color":"#FFFFFF","size":18,"mode":"glide","top":14,"dur":6,"delay":-0.25,"rot":45,"trail":"#FFFFFF"},{"icon":"plane","color":"#FFFFFF","size":18,"mode":"glide","top":24,"dur":6,"rot":45,"trail":"#EF4135"},{"shape":"firework","color":"#4D8CFF","size":40,"mode":"burst","left":60,"top":-2,"dur":2.4},{"shape":"firework","color":"#FFFFFF","size":34,"mode":"burst","left":74,"top":4,"dur":2.4,"delay":-0.8},{"shape":"firework","color":"#EF4135","size":40,"mode":"burst","left":86,"top":-4,"dur":2.4,"delay":-1.6}]},
    "tour": {"grounds":[{"h":10,"left":40,"bg":"linear-gradient(90deg, #FFFFFF 0 50%, transparent 50%) 0 50%/24px 2px repeat-x, #2B2B2B","anim":"season-ground 1.2s linear infinite"}],"actors":[{"icon":"mountain","color":"rgba(0,0,0,.16)","size":40,"mode":"none","left":74,"top":0},{"icon":"mountain","color":"rgba(0,0,0,.10)","size":30,"mode":"none","left":62,"top":8},{"icon":"bike","color":"#1A1A1A","size":22,"mode":"cross","top":25,"dur":6},{"icon":"bike","color":"#D7141A","size":22,"mode":"cross","top":25,"dur":6,"delay":-0.45},{"icon":"bike","color":"#1A1A1A","size":22,"mode":"cross","top":25,"dur":6,"delay":-0.9},{"icon":"flag-3","color":"#1A1A1A","size":20,"mode":"swing","left":88,"top":4}]}
  };
  var SVG = "http://www.w3.org/2000/svg";

  /* An icon as an inline SVG of size px, in the colour of its text (currentColor). */
  function icon(name, size) {
    var nodes = ICONS[name], svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", size);
    svg.setAttribute("height", size);
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    if (!nodes) { return svg; }
    if (nodes[0]) { svg.setAttribute("fill", "currentColor"); }
    else {
      svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor"); svg.setAttribute("stroke-width", "2");
      svg.setAttribute("stroke-linecap", "round"); svg.setAttribute("stroke-linejoin", "round");
    }
    for (var n = 1; n < nodes.length; n++) {
      var node = nodes[n], el = document.createElementNS(SVG, node[0]);
      if (typeof node[1] === "string") { el.setAttribute("d", node[1]); }
      else { for (var key in node[1]) { if (Object.prototype.hasOwnProperty.call(node[1], key)) { el.setAttribute(key, node[1][key]); } } }
      svg.appendChild(el);
    }
    return svg;
  }

  function copy(from, extra) {
    var to = {}, key;
    for (key in from) { if (Object.prototype.hasOwnProperty.call(from, key)) { to[key] = from[key]; } }
    for (key in extra) { if (Object.prototype.hasOwnProperty.call(extra, key)) { to[key] = extra[key]; } }
    return to;
  }

  /* The scene of a season, as the review computes it: {items, grounds (full width), zoneGrounds (in the scene)}.
     fest: animated (Festif); mini: the small headers of the reference page. */
  function build(id, fest, mini) {
    var fx = FX[id], k = mini ? 0.62 : 1, ty = mini ? 0.7 : 1, items = [];
    var X = function (l) { return Math.round((l - 40) / 60 * 100); };
    var base = {icon: "", size: 0, w: "auto", h: "auto", bg: "transparent", mask: "none", radius: "0", rot: "0deg",
                glow: "none", inner: "none", outer: "none", origin: "center", op: 1, obg: "none", opad: "0"};
    if (!fx) { return {items: [], grounds: [], zoneGrounds: []}; }
    (fx.particles || []).forEach(function (p) {
      var n = mini ? Math.ceil(p.n / 2) : p.n;
      for (var i = 0; i < n; i++) {
        var span = p.size[1] - p.size[0] + 1, s = Math.round((p.size[0] + (i * 7) % span) * (p.kind === "dot" ? 1 : k));
        var dur = 4 + ((i * 13) % 5) * 0.8, delay = -Number(((i * 1.37) % dur).toFixed(2));
        var color = p.colors[i % p.colors.length];
        var it = copy(base, {left: (2 + (i * 53) % 94) + "%", top: (fest && p.mode !== "twinkle" ? 0 : Math.round(((i * 17) % 44) * ty)) + "px",
                             op: 0.55 + (i % 4) * 0.15, color: color});
        if (p.kind === "dot") { it = copy(it, {w: s + "px", h: s + "px", bg: color, radius: "50%"}); }
        else if (p.kind === "confetti") { it = copy(it, {w: s + "px", h: Math.round(s * 1.5) + "px", bg: color, radius: "1px"}); }
        else if (p.kind === "petal") { it = copy(it, {w: s + "px", h: Math.round(s * 0.7) + "px", bg: color, radius: "80% 0 80% 0"}); }
        else { it = copy(it, {icon: p.icons[i % p.icons.length], size: s}); }
        if (fest) {
          if (p.mode === "twinkle") { it.inner = "season-twinkle " + (1.6 + (i % 3) * 0.7) + "s ease-in-out " + (-i * 0.4) + "s infinite"; }
          else {
            it.outer = (p.mode === "rise" ? "season-rise " : "season-fall ") + dur + "s linear " + delay + "s infinite";
            it.inner = p.kind === "confetti" ? "season-turn " + (1 + (i % 3) * 0.4) + "s linear infinite"
              : "season-sway " + (2 + i % 3) + "s ease-in-out " + (-i * 0.3) + "s infinite";
          }
        }
        items.push(it);
      }
    });
    (fx.actors || []).forEach(function (a, i) {
      var s = Math.round(a.size * k), d = a.delay || 0;
      var moving = ["cross", "fly", "arc", "slide", "glide"].indexOf(a.mode) >= 0;
      var rest = a.left === undefined || a.left === null ? 48 + (i * 11) % 30 : a.left;
      var it = copy(base, {left: X(rest) + "%", top: Math.round(a.top === undefined || a.top === null ? 8 : a.top) * ty + "px",
                           color: a.color, rot: (a.rot || 0) + "deg", glow: a.glow || "none"});
      if (a.shape === "crepe") {
        it = copy(it, {w: s + "px", h: s + "px", radius: "50%", bg: "radial-gradient(circle at 35% 40%, #B8722A 0 1.5px, transparent 2.5px), radial-gradient(circle at 64% 58%, #B8722A 0 2px, transparent 3px), radial-gradient(circle at 48% 72%, #C9822E 0 1.5px, transparent 2.5px), radial-gradient(circle, #F7C873 0 62%, #E2A04A 64%)"});
      } else if (a.shape === "bar") {
        it = copy(it, {w: Math.max(2, Math.round(4 * k)) + "px", h: s + "px", radius: "2px", bg: a.color, origin: "50% 100%"});
      } else if (a.shape === "firework") {
        it = copy(it, {w: s + "px", h: s + "px", radius: "50%", bg: "repeating-conic-gradient(" + a.color + " 0 6deg, transparent 6deg 30deg)",
                       mask: "radial-gradient(circle, transparent 0 28%, #000 30% 50%, transparent 52%)"});
      } else { it = copy(it, {icon: a.icon, size: s}); }
      if (a.trail) {
        it.opad = Math.round(70 * k) + "px";
        it.obg = "linear-gradient(90deg, transparent, " + a.trail + ") 0 50%/" + Math.round(70 * k) + "px " + (mini ? 2 : 4) + "px no-repeat";
      }
      if (a.mode === "slide") { it.top = Math.round(14 * ty) + "px"; }
      if (fest) {
        if (moving) {
          it.left = "-12%";
          it.outer = (a.mode === "slide" ? "season-ski " : "season-cross ") + a.dur + "s " + (a.mode === "slide" ? "ease-in " : "linear ") + d + "s infinite";
        }
        it.inner = {cross: "season-bob .7s ease-in-out " + d + "s infinite", fly: "season-flutter .6s ease-in-out " + d + "s infinite",
          arc: "season-arc " + (a.hop || 0.9) + "s " + d + "s infinite", slide: "season-bob .4s ease-in-out infinite",
          float: "season-float 3s ease-in-out " + d + "s infinite", pulse: "season-pulse 1.8s ease-in-out " + d + "s infinite",
          burst: "season-burst " + a.dur + "s ease-out " + d + "s infinite", spin: "season-spin " + a.dur + "s linear infinite",
          twinkle: "season-twinkle 1.6s ease-in-out " + d + "s infinite", flip: "season-flip " + (a.hop || 1.6) + "s ease-in-out " + d + "s infinite",
          eq: "season-eq " + (a.hop || 0.6) + "s ease-in-out " + d + "s infinite", glide: "none",
          swing: "season-swing 2.4s ease-in-out " + d + "s infinite", sway: "season-swing 3s ease-in-out " + d + "s infinite",
          wiggle: "season-wiggle 1.2s ease-in-out " + d + "s infinite", jump: "season-jump 1.6s ease-in-out " + d + "s infinite"}[a.mode] || "none";
        if (a.mode === "swing") { it.origin = "50% 0"; }
        if (a.mode === "sway") { it.origin = "50% 100%"; }
      } else if (a.mode === "burst") { it.op = 0.8; }
      items.push(it);
    });
    var ground = function (g) {
      return {h: Math.round(g.h * ty) + "px", bg: g.bg === "SNOW" ? SNOW : g.bg === "GRASS" ? GRASS : g.bg,
              clip: g.clip || "none", anim: fest && g.anim ? g.anim : "none"};
    };
    var gs = fx.grounds || [];
    return {items: items, grounds: gs.filter(function (g) { return !g.left; }).map(ground),
            zoneGrounds: gs.filter(function (g) { return g.left; }).map(ground)};
  }

  function grounds(holder, list) {
    list.forEach(function (g) {
      var el = document.createElement("div");
      el.className = "season-ground";
      el.style.cssText = "height:" + g.h + ";background:" + g.bg + ";clip-path:" + g.clip + ";animation:" + g.anim;
      holder.appendChild(el);
    });
  }

  /* Draws the scene of a season: its items and own grounds in scene (.appbar-scene), the grounds under the whole header
     in ground (.appbar-ground). */
  function render(scene, ground, id, fest, mini) {
    var s = build(id, fest, mini);
    scene.textContent = "";
    if (ground) { ground.textContent = ""; grounds(ground, s.grounds); }
    grounds(scene, s.zoneGrounds);
    s.items.forEach(function (a) {
      var outer = document.createElement("span"), inner = a.icon ? icon(a.icon, a.size) : document.createElement("span");
      outer.className = "season-item";
      outer.style.cssText = "left:" + a.left + ";top:" + a.top + ";opacity:" + a.op + ";animation:" + a.outer +
        ";background:" + a.obg + ";padding-left:" + a.opad;
      inner.setAttribute("class", "season-item-in");
      inner.style.cssText = (a.icon ? "" : "width:" + a.w + ";height:" + a.h + ";background:" + a.bg + ";border-radius:" + a.radius +
        ";-webkit-mask:" + a.mask + ";mask:" + a.mask + ";") + "color:" + a.color + ";transform:rotate(" + a.rot + ");transform-origin:" +
        a.origin + ";filter:" + (a.glow === "none" ? "none" : "drop-shadow(" + a.glow + ")") + ";animation:" + a.inner;
      outer.appendChild(inner);
      scene.appendChild(outer);
    });
  }

  window.BnpSeasons = {icon: icon, build: build, render: render, has: function (id) { return !!FX[id]; }};
})();
