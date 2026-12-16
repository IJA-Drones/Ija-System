// An avatar occupies 32 × 36 logical pixels. Each layer shares the same palette.
const skinTones = [
  ['#ffe5ba', '#f7c494', '#ca8165', '#ee9483'],
  ['#e9aa78', '#ce865e', '#985549', '#bd6555'],
  ['#ffebd3', '#ffd6b4', '#e59d7d', '#fe9f95'],
  ['#bd7956', '#9e5d45', '#733f39', '#904336'],
  ['#ffdb9a', '#edb579', '#b86f50', '#e28b73'],
];
const hairTones = [
  ['#26324a', '#3f5264', '#5b7586'],
  ['#63353a', '#a8533e', '#d57d49'],
  ['#4c3139', '#754442', '#a46451'],
  ['#734834', '#cc874d', '#f5c471'],
  ['#353052', '#54406a', '#856694'],
];
// Jacket shadow, fabric, shoulder highlight and tie.
const outfits = [
  ['#19334a', '#36516a', '#587991', '#40c8b1'],
  ['#372d3f', '#5b485d', '#856578', '#fa9b76'],
  ['#292e3f', '#494c61', '#697286', '#efb24b'],
  ['#253d42', '#3a6565', '#60978c', '#83d9ca'],
  ['#263855', '#465d85', '#7690ae', '#ec7360'],
];
const uniforms = {
  pilot: ['#172e48', '#254a70', '#457ca3', '#e8bc54'],
  technician: ['#723d2f', '#c06532', '#ea9952', '#ffe887'],
  team: ['#105263', '#157f87', '#49b6b4', '#a6ecdd'],
};

// Sleeve and trouser colors follow the same walking cycle and gestures as the uniforms.
const costumes = {
  country: {
    a: '#762d2c', c: '#c84932', l: '#f7834d', T: '#f9d481',
    p: '#446f96', P: '#284362', h: '#533536', H: '#744431',
    B: '#79412a', C: '#b76b36', D: '#db9142', E: '#f8c865', F: '#fff1b2',
  },
  woman: {
    a: '#383261', c: '#6254a3', l: '#a48ae3', T: '#f5b462',
    p: '#403e63', P: '#312d4b', h: '#49243a', H: '#853e42', L: '#cd7050',
  },
  hacker: {
    a: '#111b2e', c: '#233149', l: '#47637a', T: '#45f4c6',
    p: '#233149', P: '#121c2d', h: '#111925', H: '#243044',
    i: '#0c1c2d', j: '#2cf4b1', k: '#97ffe1',
  },
  hacker_violet: {
    a: '#332661', c: '#7756c5', l: '#b199fb', T: '#83dbff',
    p: '#3f435c', P: '#202637', h: '#101a29', H: '#394256',
    i: '#151934', j: '#56c9ff', k: '#bdedff',
    V: '#8c70ef', Z: '#ebebff',
  },
  airforce: {
    a: '#5277a2', c: '#86b5dc', l: '#c7e5ff', T: '#f6fbff',
    p: '#254372', P: '#192c50', h: '#302c34', H: '#463945', L: '#695752',
    N: '#182e59', A: '#30528c', R: '#597eb6', S: '#e2edf6',
  },
  army: {
    a: '#314633', c: '#657b42', l: '#98ab63', T: '#ddc579',
    p: '#6c7c41', P: '#354931', h: '#312b29', H: '#4b4030',
    B: '#835c3d', D: '#b29661', K: '#242f25', U: '#13854b',
    Y: '#ffd654', A: '#254a8c', S: '#495457',
  },
};

function uniformFor(profile, activity) {
  const role = String(profile || '').toLowerCase().trim();
  if (role === 'pilot' || role.startsWith('piloto')) return 'pilot';
  if (/^(technician|t[eé]cnico|suporte_tecnico|manuten[cç][aã]o)/.test(role)) return 'technician';
  if (role === 'team' || role.startsWith('equipe')) return 'team';
  return activity === 'fly' ? 'pilot' : null;
}

// The lit cheek and narrow far eye turn the face toward screen right.
const face = [
  '.#hhhhddddddd#',
  '.#hhhddtttttt#',
  '.#hhdsHHsstHH#',
  '.#hhdssttttst#',
  '.#dddssstttst#',
  '.#tsdssssttst#',
  '.#dddssbsstbd#',
  '..##ddssssssd#',
  '....#dddsssd#.',
  '.....#######..',
];
const hairstyles = [
  [
    '.....#######..',
    '...##HHLLHHh#.',
    '..#HLLLHHHHHh#',
    '.#HHHHHHHHHhh#',
    '.#HLHHhhhHHhh#',
    '.#HHHhdddhdhh#',
    '.#hHhddssddss#',
    '.#hhh#........',
  ],
  [
    '.....######...',
    '...##HHLLHH##.',
    '..#HLLHHHHHHH#',
    '.#HLHHHHHhhHH#',
    '.#HHHHHHhddhh#',
    '#hHHHHhddssdh#',
    '#hHHHhddssssd#',
    '#hHHhd........',
  ],
  [
    '....#######...',
    '..##HLLHHHH##.',
    '.#HLLHHHHHHHh#',
    '.#HHHHHHHHHhh#',
    '.#HHHHhhHHhhh#',
    '.#hHHhddhhddh#',
    '.#hhhddssddsd#',
    '.#hhd.........',
  ],
  [
    '....###.###...',
    '..##HLH#HHL##.',
    '.#HLHHHHHHHHH#',
    '.#HHHHLHHHHhh#',
    '#HHLHHHHhHHhh#',
    '#HHHHhhhdhhdd#',
    '.#hHhdddsddss#',
    '.#hhd.........',
  ],
];
const jacket = [
  '...######..',
  '..#lcdsdw#.',
  '.#llcwTwcl#',
  '#lclcwTwcl#',
  '#ccacwTwcc#',
  '#ccacwTwcc#',
  '#caaccTwac#',
  '#caaccTca#.',
  '#aaaccccw#.',
  '#aacccacc#.',
  '.#aaaaaaa#.',
  '..#######..',
];

// Arms and legs move in opposite pairs. The shoe nearest the viewer lands lower.
function drawBody(stamp, activity, phase, uniform, raisedArm) {
  const walking = activity === 'walk';
  const stride = walking ? [4, 3, 0, -2, -4, -3, 0, 2][phase] : 0;
  const lift = walking && phase % 4 === 2 ? 1 : 0;
  const swing = Math.round(stride / 2);
  function leg(x, offset, near, raised) {
    const heel = (near ? 32 : 31) - (raised ? 2 : 0);
    const fabric = near ? '#ppP#' : '#pPP#';
    for (let y = 23 - lift; y < heel; y++) {
      const t = (y - 23 + lift) / (heel - 23 + lift);
      const knee = raised && t > .2 && t < .7 ? 1 : 0;
      const cloth = uniform === 'army' ? ['#pcP#', '#lBP#', '#cBB#', '#apP#'][(y + Number(near)) % 4] : fabric;
      stamp(x + Math.round(offset * t) + knee, y, [cloth]);
    }
    if (uniform === 'army') {
      stamp(x + offset, heel - 3, [
        '#KKK#..', '#gSg#..', '#Sgg#..', '#gSg##.', '#ggSSg#', '#######',
      ]);
      return;
    }
    if (uniform === 'country') {
      stamp(x + offset, heel - 4, [
        '#DDC#..', '#CBB#..', '#BCB#..', '#BCB#..', '#CCD##.', '#BCDDC#', '##B####',
      ]);
      return;
    }
    if (uniform === 'hacker' || uniform === 'hacker_violet' || uniform === 'woman') {
      stamp(x + offset, heel, ['#PP##..', '#alll##', uniform === 'woman' ? '.#####.' : '.#TTTT#']);
      return;
    }
    if (uniform === 'airforce') {
      stamp(x + offset, heel, ['#PP##..', '#ggGg##', '.######']);
      return;
    }
    stamp(x + offset, heel, near
      ? ['#PP##..', '#amww##', '.######']
      : ['#PP##..', '#aamm##', '.######']);
  }

  leg(walking ? 15 : 16, -stride, false, walking && (phase === 1 || phase === 2));
  leg(walking ? 13 : 12, stride, true, walking && (phase === 5 || phase === 6));
  if (walking || activity === 'idle') {
    stamp(19 + swing, 16 - lift, ['###.', '#ac#', '#aa#', '#aa#', '#ca#', '#aa#', '#mm#']);
    stamp(19 + stride, 22 - lift - Math.abs(swing), ['.##.', '#ts#', '#sd#', '.##.']);
  }
  stamp(10, 13 - lift, jacket);
  if (uniform === 'pilot') {
    stamp(14, 16 - lift, ['TTcccTT', 'aaacaac', 'cccaccc', 'cccacTT', 'cccaccT', 'aaamaca']);
  } else if (uniform === 'technician') {
    stamp(14, 16 - lift, ['TcaacT', 'TcaacT', 'TcaacT', 'TcaacT', 'mmmmmm', 'ccaacc', 'TTTTTT']);
  } else if (uniform === 'team') {
    stamp(14, 16 - lift, ['llcacl', 'clcacc', 'ccaccc', 'ccclww', 'cccaww', 'cccccc']);
  } else if (uniform === 'country') {
    stamp(13, 15 - lift, [
      'lcldslc#', 'caawcacl', 'llcTcllc', 'cacwcacc', 'ccacccac', 'llcTcllc',
      'cacwcac#', 'BBBBBBBB', 'BBBETEB#', 'pppFFFp#',
    ]);
  } else if (uniform === 'woman') {
    stamp(13, 15 - lift, ['lcwswcl#', 'alwTwla#', 'clwwwlc#', 'calwlac#', 'ccalaac#', 'ccaTac#', 'ccalcc#', 'lcaaacl']);
  } else if (uniform === 'hacker') {
    stamp(12, 14 - lift, [
      'llcaahacl', 'ccllTTlac', 'accaaaccc', 'ccaTacTac', 'ccaTacTac', 'ccaacaaac',
      'accaaallc', 'acalllac#', 'caaaaaac#', 'aaaccccaa',
    ]);
  } else if (uniform === 'hacker_violet') {
    stamp(12, 14 - lift, [
      'laHHHHHal', 'cllPggPll', 'ccclHHTcc', 'acclaHTcl', 'cccaZHTcc', 'ccaaZHTaa',
      'clVaZHTcl', 'aVacZHTlc', 'cccaZHTcc', 'aaaagggga',
    ]);
  } else if (uniform === 'airforce') {
    stamp(12, 15 - lift, [
      'NNAlwllNN', 'ccccwlacc', 'laacaclll', 'cclcSccac', 'clllaccll', 'ccacScccc',
      'ccccacccc', 'ccccSccc#', 'NNNNSSNN#', 'pppPppPP#',
    ]);
  } else if (uniform === 'army') {
    stamp(12, 15 - lift, [
      'aacKcKacl', 'cllBaacBB', 'aBBcaKKKT', 'cllDKllcc', 'aBcaKcBac',
      'aaccKcDlc', 'clcBKaaB#', 'cBBcKccl#', 'KKKKDDKK#', 'acBccPBP#',
    ]);
  }
  if (raisedArm) return;
  stamp(10, 15 - lift, ['.###', '#llc#', '#lcc#', '#cca#', '#cca#']);
  stamp(10 - swing, 18 - lift, ['#cca#', '#cca#', '#cca#', '#caa#', '#maa#']);
  if (uniform === 'country') stamp(11 - swing, 18 - lift, ['cal', 'lll', 'cal', 'aca', 'TTa']);
  if (uniform === 'hacker') stamp(11 - swing, 20 - lift, ['cca', 'Tla', 'aaa']);
  if (uniform === 'hacker_violet') stamp(11 - swing, 18 - lift, ['ZZl', 'cca', 'ZZl', 'cla', 'aaa']);
  if (uniform === 'airforce') {
    stamp(11, 16 - lift, ['NNSN', 'AAAN']);
    stamp(11 - swing, 20 - lift, ['lal', 'tsd', 'ssd']);
  } else if (uniform === 'army') {
    stamp(11, 16 - lift, ['llca', 'Bcac']);
    stamp(10 - swing, 18 - lift, ['UUYUU', 'UYAYU', 'UUYUU', '#cBD#', '#KaK#']);
  }
  if (walking || activity === 'idle' || activity === 'welcome' || activity === 'coffee') {
    stamp(10 - stride, 22 - lift - Math.abs(swing), ['.##.', '#ts#', '#sd#', '.##.']);
  }
}

function drawActivity(stamp, activity, phase, uniform) {
  const lift = phase >= 2 && phase <= 4 ? 1 : 0;
  switch (activity) {
    case 'fly':
      stamp(12, 17, [
        '...#.......#...', '...#.......#...', '...#.......#...', '.#############.',
        '#lllccccccccll#', '#P##PijjjiP##P#', '#PPPPikkkiPPPP#', '#PPPPiiiiiPPPP#',
        '.####mmmmm####.', '..##.......##..',
      ]);
      stamp(13 + lift, 21, ['.mw.', '.##.']);
      stamp(22 - lift, 21, ['.wm.', '.##.']);
      stamp(11 + lift, 22, ['#tts', '#ssd', '.##.']);
      stamp(24 - lift, 22, ['stt#', 'dss#', '.##.']);
      break;
    case 'phone':
      stamp(20, 15 - lift, [
        '.####.', '#iijj#', '#ijjk#', '#ikjj#', '#ijjj#', '#iiwi#', '.####.', '#sst#.', '#ddd#.',
      ]);
      stamp(18 + lift, 19, ['.tt#', '#sd#', '#dd#']);
      break;
    case 'box':
      stamp(11, 17 - lift, [
        '..###########.', '.#yyywwyyyyPp#', '#yyyywwyyyPPp#', '###########pp#',
        '#ooowwooooPpp#', '#oooooooooPpp#', '#owwwwooooPpp#', '#owmmwooooPp#.',
        '#oooooooooP#..', '###########...',
      ]);
      stamp(10, 21 - lift, ['#tt#', '#sd#', '.##.']);
      stamp(21, 21 - lift, ['#st#', '#ds#', '.##.']);
      break;
    case 'book':
      stamp(10, 17, [
        '.####....####.', '#wwww####wwwm#', '#wmwww##wwmmw#',
        '#rwwmm##mmwwr#', '#rrrww##wwrrr#', '#rrrrr##rrrrr#',
        '#rryrr##rryrr#', '.####r##r####.', '.....####.....',
      ]);
      stamp(11, 21, ['tt#', 'sd#']);
      stamp(19 - lift, 21 - lift, ['#st#', '#ds#']);
      break;
    case 'report':
      stamp(12, 17, [
        '.##########.', '#mwwwwwwwwm#', '#mwijjjwwwm#', '#mwwwwwwwwm#',
        '#mwPPPPPwwm#', '#mwwwwwwwwm#', '#mwPPPwwwwm#', '#mwwwwwwwmm#',
        '.##########.',
      ]);
      stamp(10, 21, ['.##.', '#sst', '#dst', '.##.']);
      stamp(17 + phase % 4, 16 + (phase >= 4 ? 2 : 0), [
        '.....##.', '....#rr#', '...#wy#.', '..#yy#..', '.#yy#ss#', '.#t#ssd#', '#...##..',
      ]);
      break;
    case 'repair':
      stamp(11, 18, [
        '...###...', '.##mwm##.', '.#mwPwm#.', '#mwP#Pwm#', '#mp#i#pm#',
        '#mwP#Pwm#', '.#mwPwm#.', '.##mwm##.', '...###...',
      ]);
      stamp(10, 21, ['.##.', '#sst', '#dst', '.##.']);
      stamp(17 + lift, 16 - 2 * lift, [
        '.....##...', '....#wm.##', '....#wm#m#', '....#pmmm#',
        '...#mPPp#.', '..#mp###..', '.#mp#ss#..', '#mp#tsd#..', '#p#.###...', '.#........',
      ]);
      if (lift) stamp(25, 12, ['..y..', '.ywy.', '..y..', '.....', '....y']);
      break;
    case 'welcome':
      stamp(20, 16, ['...###.', '..#llc#', '.#lcca#', '#lcca#.', 'ccca#..', 'aaa#...', '###....']);
      stamp(23 + lift, 11 - lift, ['.#.#.', '#t#t#', '#sts#', '#sssd', '#ssd#', '.#d#.', '.##..']);
      break;
    case 'coffee':
      stamp(18, 18, ['.######..', '.#hhhh###', '.#wwwmmw#', '#stwwmm##', '#sswmmm#.', '.######..']);
      stamp(22, 14 - lift, ['.m..', 'm..m', '...m']);
      break;
    case 'map':
      stamp(10, 17, [
        '.###.....###..', '#wwm##.##mww#.', '#wkkmw#wwmkw#.', '#wjkmwwmmkkw#.',
        '#wjkmkkwkkjw#.', '#wwjmjwmjjww#.', '#mmm#wmww#mm#.', '.###.####.##..',
      ]);
      stamp(17, 18, ['.rrr.', 'rrwrr', '.rrr.', '..r..']);
      stamp(10, 21, ['#ts', '#ds', '.##']);
      stamp(20 - lift, 21 - lift, ['ttd#', '.dd#', '..#.']);
      break;
    default:
      stamp(11, 17, [
        '.############.', '#kkiiiiiiiikk#', '#kijjjiiiiiii#', '#kiijjjjjiiij#',
        '#kiiiiiiiiiij#', '#kiijjjiiiiij#', '##############', '#mpmpmpmpmpmm#',
        '#mmmmppppmmmm#', '.############.',
      ]);
      if (uniform === 'hacker' || uniform === 'hacker_violet') {
        stamp(12, 18, ['iiiiiiiiiiii', 'ijiiiiiiiiii', 'iijiiiiiiiii', 'ijijjjiiiiii', 'iiiiiiiiiiii']);
        if (phase < 4) stamp(19, 21, ['kk']);
      } else stamp(17 + phase % 4, 19, ['y']);
      stamp(10, 22 + lift, ['#sts', '#dds', '.##.']);
      stamp(21, 23 - lift, ['sts#', 'sdd#', '.##.']);
      break;
  }
}

function drawSunglasses(stamp, top, reflection) {
  stamp(12, top + 6, [
    '..gggggggggg', 'ggg' + reflection + 'Gggg' + reflection + 'Ggg',
    '..gGggg.gGgg', '...ggg...gg.',
  ]);
}

function drawCustomHead(stamp, top, style, blink) {
  if (style === 'country') {
    // A pinched straw crown, leather band and brim curling up on either side.
    stamp(5, top, [
      '.......####.####......', '......#FFEE#EEEED#....', '.....#FEEDDEEEDDCD#...',
      '.....#EEFEDDEDDDCC#...', '.##..#BBBBBBBBFEBB#.##', '#FE##DEFFFFFFFFFEEDDE#',
      '.#DDEEEEEEEEEDDDDDDC#.', '..###CCCBBBBBBBB###...',
    ]);
    stamp(10, top + 7, ['#HHh', '#hHh', '#shd', '.#hh']);
    drawSunglasses(stamp, top + 1, 'V');
    stamp(18, top + 11, ['hh']);
  } else if (style === 'hacker' || style === 'hacker_violet') {
    stamp(7, top, [
      '......########....', '....##llccccca##..', '...#llcccccccllc#.', '..#llcca######cc#.',
      '.#llca#HHhhHHh#l#.', '.#lcagghhhddssd#g#', '#lccggg.......d#T#', '#lcaagg........#j#',
      '#ccaag.........#j#', '#ccaag.........#i#', '#lcaag#.......d#i#', '.#lcaag#......#aj#',
      '.#lcaaag##...#aj#.', '..#llccaa####aj#..', '...##llcTTTTcc#...', '.....#########....',
    ]);
    if (style === 'hacker_violet') {
      stamp(7, top, [
        '......########....', '....##GGHHHHhH##..', '...#GGHhhhhHHGGl#.', '..#GHHh######hHH#.',
        '.#GHhh#......#hH#.', '.#HHh#.........#g#', '#GHhh#..........V#', '#HHhh#..........l#',
        '#HHhh#..........l#', '#GHhh#..........V#', '#GHhh##........#a#', '.#HHhhg#......#aV#',
        '.#lHHhhg##...#aV#.', '..#lGHhhh####aV#..', '...##lGHTTTTcc#...',
      ]);
      stamp(7, top + 6, ['.###.', '#VlV#', '#VTV#', '#aVa#', '.###.']);
    }
    drawSunglasses(stamp, top + 1, 'j');
    stamp(18, top + 11, ['hh']);
  } else if (style === 'woman') {
    stamp(8, top, [
      '.....########...', '...##HLLHHHHH#..', '..#HLLHHHLHHLH#.', '.#HLHHHHHhHHHHh#',
      '.#LHHHLLHhdhHHh#', '#HLHHHHHhdssdhH#', '#HHHHHhhdHHstHH#', '#HLHHhh.......s#',
      '#HLHHhd........#', '#HHHHsd........#', '#HHHhTsbb....b.#', '#hLHhT#...rr..#.',
      '#hHHHh##.....#..', '.#hLHHh######...', '.#hHHHh#........', '..#hHHHh#.......',
      '...#hhHh#.......', '....##hh#.......', '......##........',
    ]);
    stamp(15, top + 7, blink ? ['.hh..hh'] : ['h#...#h', '.#...#.']);
  } else if (style === 'army') {
    stamp(9, top, [
      '....##########....', '..##llcccaBBBD#...', '.#cllBBBDcccaac#..',
      '.#aBBDccllaaBcB#..', '#acccaaBKcccclcc#.', '#KaaKKKccclllccca#',
      '.#HHh###########..', '.#hHh.............', '.#hHh.............', '.#shd.............',
    ]);
    stamp(16, top + 7, blink ? ['h...h'] : ['#...#', '#...#']);
    stamp(18, top + 11, ['hh']);
  } else if (style === 'airforce') {
    stamp(9, top, [
      '..........####.', '......####RRAN#', '...###RRAAAANN#', '.##RRAAANNNNSA#',
      '#RAANNNSAAAAAA#', '#AARRAAAASSSAN#', '#NNNNNNNNNNNNN#',
      '.#HHh.........', '.#hHh.........', '.#shd.........',
    ]);
    stamp(16, top + 7, blink ? ['h...h'] : ['#...#', '#...#']);
    stamp(18, top + 11, ['hh']);
  }
}

// The office clock runs at 8 Hz. Stagger the two salutes, with a one-second hold.
const saluteStart = {army: 64, airforce: 152};
const saluteFrames = [0, 0, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 2, 1, 0, 0];

export function salutePose(appearance, status, standingTicks) {
  if (status !== 'online' || !Object.hasOwn(saluteStart, appearance)) return null;
  return saluteFrames[standingTicks % 240 - saluteStart[appearance]] ?? null;
}

function drawSalutingArm(stamp, uniform, pose) {
  // The right arm is closest to the viewer. The fingers reach the rim of the cap.
  const army = uniform === 'army';
  if (pose === 1) {
    stamp(6, 15, [
      '....####..', '...#llcc#.', '..#lccca#.', '.#lccaa#..', '#lcca##...', '#ccaa#....', '.####.....',
    ]);
    stamp(6, 14, army ? [
      '......###.', '.....#tts#', '....#tsd#.', '...#aKd#..', '..#cBa#...', '.#lBc#....', '#cca#.....', '.###......',
    ] : [
      '......###.', '.....#tts#', '....#tsd#.', '...#tsd#..', '..#tsd#...', '.#tsd#....', '#ssd#.....', '.###......',
    ]);
    return;
  }
  const reach = pose === 3;
  const x = reach ? 3 : 4;
  const y = reach ? 14 : 16;
  stamp(x, y, army ? [
    '..#########.', '.#clBDcUYYU#', '#cllBBcUAYU#', '#acPBaaUYYU#', '.#aaKKaacaa#', '..#########.',
  ] : [
    '..#########.', '.#tclllcNNS#', '#tsllccccAA#', '#daccaaaaac#', '.#aaaaaaaac#', '..#########.',
  ]);
  if (reach) {
    stamp(3, 6, [
      '..........###', '........##tt#', '.......#ttss#', '......#tssd#.', '.....#tssd#..',
      ...(army ? ['....#KKdd#...', '...#cBK##....', '..#lcBa#.....', '.#clBa#......', '#ccca#.......', '#aca#........']
               : ['....#tssd#...', '...#tssd#....', '..#tssd#.....', '.#tssd#......', '#tssd#.......', '#ssd#........']),
      '.###.........',
    ]);
  } else {
    stamp(4, 9, [
      '......##.', '.....#tt#', '....#tts#', '...#tss#.', '..#tsd#..',
      ...(army ? ['..#KaK#..', '.#clBa#..', '.#cBa#...', '#cca#....', '#aa#.....']
               : ['..#tsd#..', '.#tssd#..', '.#tsd#...', '#tsd#....', '#sd#.....']),
      '.##......',
    ]);
  }
}

export function drawGuest(ctx, seed, status, frame, activity = 'screen', profile, appearance, pose = null) {
  const id = Math.abs(Math.trunc(seed));
  const style = id % hairstyles.length;
  const [t, s, d, b] = skinTones[(id * 3 + Math.floor(id / 5)) % skinTones.length];
  const [h, H, L] = hairTones[(id * 2 + style) % hairTones.length];
  const custom = Object.hasOwn(costumes, appearance);
  const uniform = custom ? appearance : uniformFor(profile, activity);
  const [a, c, l, T] = uniforms[uniform] || outfits[(id + style * 2) % outfits.length];
  const colors = {
    t, s, d, b, h, H, L, a, c, l, T,
    '#': '#182131', w: '#fff5e0', p: '#465469', P: '#303b4e',
    i: '#1c566a', j: '#4cd2d0', k: '#b0fff0', m: '#c8ddea',
    y: '#ffbe46', r: '#ff6568', o: '#cf803b',
    g: '#07101f', G: '#263e57', V: '#92bfdf',
    ...costumes[uniform],
  };
  function stamp(left, top, rows) {
    rows.forEach((row, y) => {
      for (let x = 0; x < row.length; x++) {
        if (row[x] === '.') continue;
        ctx.fillStyle = colors[row[x]];
        ctx.fillRect(left + x, top + y, 1, 1);
      }
    });
  }

  const phase = (frame + id * 3) % 8;
  const walking = activity === 'walk';
  const saluting = pose !== null && !walking && status === 'online' && Object.hasOwn(saluteStart, appearance);
  if (saluting) activity = 'idle';
  if (!walking && activity !== 'idle') {
    if (status === 'offline') activity = 'idle';
    if (status === 'away') activity = 'coffee';
  }
  const lift = walking ? Number(phase % 4 === 2) : Number(status === 'online' && (phase === 2 || phase === 3));
  const top = saluting ? 1 : 1 - lift;
  if (uniform === 'woman') {
    stamp(8, top + 6, Array(12).fill('#hHHh#.......#Hh#'));
    stamp(8, top + 18, ['.#hhh#......#hh#.', '..###........##..']);
  } else if (!custom && style === 1) {
    stamp(9, top + 6, Array(10).fill('#hHHh#.....#hh#'));
    stamp(9, top + 16, ['.####.......##.']);
  }
  drawBody(stamp, activity, phase, uniform, saluting && pose > 0);
  stamp(14, 13, ['#ddd#', '#ddsw']);
  stamp(9, top + 4, face);
  const blink = frame !== 0 && phase === 6 && status !== 'offline';
  if (custom) {
    drawCustomHead(stamp, top, uniform, blink);
  } else {
    stamp(9, top, hairstyles[style]);
    stamp(16, top + 7, blink ? ['h...h'] : ['#...#', '#...#']);
    if (id % 7 === 0) {
      stamp(13, top + 6, ['..hhhh.hhh', 'hh...hhh.h', '..hhhh.hhh']);
    }
    if (uniform === 'pilot') {
      stamp(9, top, [
        '....########...', '..##llccccc##..', '.#llcccccTccc#.', '.#lcccccTTTcc#.',
        '.#accaaaaaaaa###', '.#aa###########.',
      ]);
      stamp(9, top + 5, ['..##.....', '.#a#.....', '#llc#....', '#lla#....', '#cca#....', '.##a#....', '....###p#']);
    } else if (uniform === 'technician') {
      stamp(8, top, [
        '.....#######....', '...##ywyywyy##..', '..#ywwyywyyyy#..', '..#yyyyoyyyyo#..',
        '.#oooooooooooo#.', '.#yyyyyyyyyyyyy#', '..#############.',
      ]);
    }
    stamp(18, top + 11, ['hh']);
  }
  if (saluting && pose > 0) drawSalutingArm(stamp, uniform, pose);
  if (!walking && activity !== 'idle') drawActivity(stamp, activity, phase, uniform);
}
