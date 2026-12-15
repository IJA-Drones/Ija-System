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
function drawBody(stamp, activity, phase, uniform) {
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
      stamp(x + Math.round(offset * t) + knee, y, [fabric]);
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
  }
  stamp(10, 15 - lift, ['.###', '#llc#', '#lcc#', '#cca#', '#cca#']);
  stamp(10 - swing, 18 - lift, ['#cca#', '#cca#', '#cca#', '#caa#', '#maa#']);
  if (walking || activity === 'idle' || activity === 'welcome' || activity === 'coffee') {
    stamp(10 - stride, 22 - lift - Math.abs(swing), ['.##.', '#ts#', '#sd#', '.##.']);
  }
}

function drawActivity(stamp, activity, phase) {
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
      stamp(17 + phase % 4, 19, ['y']);
      stamp(10, 22 + lift, ['#sts', '#dds', '.##.']);
      stamp(21, 23 - lift, ['sts#', 'sdd#', '.##.']);
      break;
  }
}

export function drawGuest(ctx, seed, status, frame, activity = 'screen', profile) {
  const id = Math.abs(Math.trunc(seed));
  const style = id % hairstyles.length;
  const [t, s, d, b] = skinTones[(id * 3 + Math.floor(id / 5)) % skinTones.length];
  const [h, H, L] = hairTones[(id * 2 + style) % hairTones.length];
  const uniform = uniformFor(profile, activity);
  const [a, c, l, T] = uniforms[uniform] || outfits[(id + style * 2) % outfits.length];
  const colors = {
    t, s, d, b, h, H, L, a, c, l, T,
    '#': '#182131', w: '#fff5e0', p: '#465469', P: '#303b4e',
    i: '#1c566a', j: '#4cd2d0', k: '#b0fff0', m: '#c8ddea',
    y: '#ffbe46', r: '#ff6568', o: '#cf803b',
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
  if (!walking && activity !== 'idle') {
    if (status === 'offline') activity = 'idle';
    if (status === 'away') activity = 'coffee';
  }
  const lift = walking ? Number(phase % 4 === 2) : Number(status === 'online' && (phase === 2 || phase === 3));
  const top = 1 - lift;
  if (style === 1) {
    stamp(9, top + 6, Array(10).fill('#hHHh#.....#hh#'));
    stamp(9, top + 16, ['.####.......##.']);
  }
  drawBody(stamp, activity, phase, uniform);
  stamp(14, 13, ['#ddd#', '#ddsw']);
  stamp(9, top + 4, face);
  stamp(9, top, hairstyles[style]);
  const blink = frame !== 0 && phase === 6 && status !== 'offline';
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
  if (!walking && activity !== 'idle') drawActivity(stamp, activity, phase);
}
