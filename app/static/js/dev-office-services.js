// Furniture for the municipal services and health wings.
const teal = ['#a0e4d8', '#379795', '#286d79'];
const blue = ['#93bde8', '#467ab2', '#335b89'];
const enamel = ['#f5f5e9', '#cfdce0', '#90abb9'];
const coral = ['#ff9a78', '#e35950', '#ad3f42'];

function reception(tools, x, y, finish) {
  const { box, front } = tools;
  box(x, y, 0, 4.2, 1.15, 1.15, ...finish);
  front(x + .1, y + 1.16, .1, 4, .13, '#334b62', null);
  box(x - .1, y - .1, 1.15, 4.4, 1.35, .15, ...enamel);
}

function files(tools, x, y, width) {
  const { box, front, wood } = tools;
  const spines = ['#718fac', '#d8885d', '#52a79c', '#e1b258', '#b4bec9'];
  box(x, y, 0, width, .84, 2.08, ...wood);
  for (const shelf of [.13, 1.12]) {
    front(x + .1, y + .85, shelf, width - .2, .84, '#574344');
    for (let i = 0; i < Math.floor((width - .2) / .32); i++) {
      const left = x + .12 + i * .32;
      const height = i % 3 === 1 ? .65 : .79;
      front(left, y + .86, shelf, .29, height, spines[i % spines.length]);
      front(left + .06, y + .87, shelf + .16, .17, .12, '#fff0ce', null);
    }
  }
}

function counterBell({ box, dark }, x, y) {
  box(x, y, 1.3, .54, .49, .09, ...dark);
  box(x + .05, y + .05, 1.39, .44, .39, .18, '#ffdc78', '#d59434', '#a76532');
  box(x + .2, y + .18, 1.57, .13, .12, .1, ...dark);
}

function telephone({ box, top, dark }, x, y) {
  box(x, y, 1.07, 1.03, .87, .19, ...coral);
  box(x + .07, y + .07, 1.26, .24, .31, .21, ...dark);
  box(x + .76, y + .07, 1.26, .24, .31, .21, ...dark);
  box(x + .12, y + .12, 1.46, .84, .2, .11, ...dark);
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      top(x + .31 + i * .16, y + .43 + j * .125, 1.27, .1, .08, '#fff6dc', null);
    }
  }
}

function classSeat({ box, metal }, x, y) {
  for (const leg of [x, x + .77]) box(leg, y, 0, .09, .7, .53, ...metal);
  box(x - .04, y - .05, .52, .94, .83, .15, ...blue);
  box(x - .04, y + .63, .65, .94, .13, .59, ...blue);
}

function trainingRoom(tools) {
  const { box, front, polygon, dark, metal } = tools;
  // Pull-down projection screen, slide and projector on a wheeled stand.
  front(1.27, .31, .64, 4.4, 1.95, '#fff8de');
  box(1.14, .25, 2.53, 4.66, .22, .15, ...dark);
  front(1.27, .34, .62, 4.4, .1, '#3b5160');
  front(1.54, .34, .98, 1.63, 1.26, '#427db5', null);
  polygon([[2.13, .35, 1.16], [2.13, .35, 2.06], [2.85, .35, 1.61]], '#ffecab', null);
  for (let i = 0; i < 4; i++) {
    front(3.45, .35, 2.07 - i * .29, i === 3 ? 1.05 : 1.79, .12, i ? '#7a9daa' : '#317c90', null);
  }
  box(5.62, 2.25, 0, 1.04, .91, .13, ...dark);
  box(6.01, 2.47, .13, .24, .37, 1.02, ...metal);
  box(5.53, 2.15, 1.15, 1.25, 1.06, .34, ...enamel);
  front(5.69, 3.22, 1.21, .61, .17, '#59728b');
  for (const y of [1.64, 2.97]) {
    for (const x of [3.83, 2.34, .85]) classSeat(tools, x, y);
  }
}

// Let illustrations use a 100 × 50 drawing plane on the angled face of a screen.
function screenArt({ ctx, point }, x, y, z, width, height, draw) {
  const [left, top] = point(x, y, z + height);
  const [right, far] = point(x + width, y, z + height);
  const [, bottom] = point(x, y, z);
  ctx.save();
  ctx.transform((right - left) / 100, (far - top) / 100, 0, (bottom - top) / 50, left, top);
  draw(ctx);
  ctx.restore();
}

function mosquito(ctx) {
  ctx.fillStyle = '#10384b';
  ctx.fillRect(0, 0, 100, 50);
  ctx.strokeStyle = '#5bcbb8';
  ctx.lineWidth = 1.7;
  for (const x of [5, 95]) {
    for (const y of [5, 45]) {
      ctx.beginPath();
      ctx.moveTo(x < 50 ? 15 : 85, y);
      ctx.lineTo(x, y);
      ctx.lineTo(x, y < 25 ? 12 : 38);
      ctx.stroke();
    }
  }
  ctx.lineWidth = 2.2;
  ctx.strokeStyle = '#e6ffdb';
  ctx.lineCap = 'round';
  for (const [knee, height, foot] of [[25, 24, 17], [39, 34, 28], [62, 33, 68]]) {
    ctx.beginPath();
    ctx.moveTo(51, 22);
    ctx.lineTo(knee, height);
    ctx.lineTo(foot, 43);
    ctx.stroke();
  }
  ctx.beginPath();
  ctx.moveTo(59, 22);
  ctx.lineTo(81, 34);
  ctx.stroke();
  for (const [cx, cy, angle] of [[35, 12, .43], [48, 12, 1.03]]) {
    ctx.beginPath();
    ctx.ellipse(cx, cy, 14, 4, angle, 0, Math.PI * 2);
    ctx.fillStyle = '#6bcac9';
    ctx.fill();
    ctx.stroke();
  }
  ctx.fillStyle = '#ffc66e';
  for (const [cx, cy, w, h] of [[36, 20, 15, 3], [51, 22, 7, 5], [61, 21, 3.8, 3.8]]) {
    ctx.beginPath();
    ctx.ellipse(cx, cy, w, h, .2, 0, Math.PI * 2);
    ctx.fill();
  }
}

function surveillance(tools) {
  const { box, front, polygon, dark, metal, chair } = tools;
  box(.92, .27, .65, 4.95, .18, 2.03, ...dark);
  front(1.07, .46, .78, 4.65, 1.76, '#87c6da');
  const districts = [
    ['#8cbd76', [[1.24, 2.17], [2, 2.41], [2.9, 2.22], [2.57, 1.62], [1.52, 1.4]]],
    ['#f1c458', [[1.52, 1.4], [2.57, 1.62], [3.42, 1.4], [2.88, .91], [1.9, 1.02]]],
    ['#ea7156', [[2.57, 1.62], [2.9, 2.22], [3.89, 2.35], [4.41, 1.9], [3.42, 1.4]]],
    ['#80b971', [[3.42, 1.4], [4.41, 1.9], [5.18, 1.58], [4.82, 1.14], [3.9, .97]]],
  ];
  for (const [color, corners] of districts) {
    polygon(corners.map(([x, z]) => [x, .47, z]), color, '#345b61');
  }
  for (const [i, color] of ['#dc564c', '#f4c453', '#82c472'].entries()) {
    front(5.26, .48, 2.25 - .3 * i, .24, .22, color);
  }
  box(1.13, 1.01, 0, 4.72, .79, .68, ...metal);
  front(1.3, 1.81, .17, 4.38, .34, '#284454');
  for (let i = 0; i < 7; i++) front(1.52 + i * .53, 1.82, .27, .22, .11, '#78dacf', null);
  chair(3.3, 2.89);
}

function notices({ box, front, wood, polygon, paper }) {
  box(1, .25, .63, 4.41, .17, 2, ...wood);
  front(1.12, .43, .75, 4.17, 1.76, '#b7744e');
  for (const [x, z, color] of [[1.31, 1.3, '#fff1ca'], [2.55, 1.57, '#bee3ea'], [3.79, 1.11, '#ffdd8c']]) {
    front(x, .44, z, 1.04, .81, color);
    for (let line = 0; line < 3; line++) {
      front(x + .14, .45, z + .16 + line * .15, .7, .055, '#877963', null);
    }
    front(x + .44, .46, z + .68, .16, .16, '#d34546');
  }
  box(4.96, 1.23, 0, 1.68, 1.07, 1.51, ...blue);
  front(5.18, 2.31, 1.12, 1.23, .16, '#203b52');
  front(5.34, 2.31, .33, .9, .49, '#fff4dc');
  polygon([[5.34, 2.32, .82], [5.79, 2.32, .52], [6.24, 2.32, .82]], '#edd09c');
  box(1.06, 1.45, 0, 3.42, 1.25, .77, ...wood);
  for (const x of [1.28, 2.85]) {
    box(x, 1.68, .78, 1.34, .81, .11, ...paper);
    polygon([[x, 1.68, .9], [x + .67, 2.23, .9], [x + 1.34, 1.68, .9]], '#fff5d7');
  }
}

export function furnishServices(room, tools) {
  const { box, front, top, polygon, wood, dark, paper, desk, monitor, plant, chair, drawers } = tools;
  switch (room) {
    case 'clients':
      plant(5.97, .91);
      chair(3.28, 1.29);
      reception(tools, 1.35, 2.18, wood);
      counterBell(tools, 4.55, 2.52);
      box(1.85, 2.36, 1.3, 1.33, .85, .09, ...paper);
      top(2.46, 2.38, 1.4, .06, .79, '#ad8c65', null);
      break;
    case 'admin':
      files(tools, 5.2, .35, 1.67);
      desk(.69, .52);
      monitor(1.26, .72);
      box(3.9, 1, 1.08, .87, .96, .2, ...paper);
      drawers(5.48, 2.1, 1.18);
      chair(2.45, 3.13);
      break;
    case 'support':
      drawers(5.72, .35, 1.68);
      desk(1.08, .55);
      monitor(3.47, .72);
      telephone(tools, 1.55, 1.05);
      chair(4.09, 3.14);
      plant(.69, 1.01);
      break;
    case 'documents':
      files(tools, 2.94, .3, 3.79);
      files(tools, .34, .3, 2.54);
      drawers(5.59, 1.7, 1.48);
      drawers(5.59, 3, 1.48);
      box(1.35, 2.18, 0, 1.44, 1.01, .8, ...wood);
      box(1.27, 2.1, .8, 1.6, 1.18, .16, ...paper);
      front(1.72, 3.2, .3, .66, .29, '#fff1ca');
      break;
    case 'training':
      trainingRoom(tools);
      break;
    case 'surveillance':
      surveillance(tools);
      break;
    case 'lab':
      box(2.42, 1, 0, 2.16, 1.11, .16, ...dark);
      box(3.25, 1.23, .16, .49, .4, .57, ...dark);
      box(1.22, 1.15, .66, 4.58, .26, 2, ...dark);
      screenArt(tools, 1.37, 1.42, .79, 4.28, 1.74, mosquito);
      break;
    case 'health':
      plant(.78, 1);
      reception(tools, 1.85, 1.51, teal);
      box(4, 1.77, 1.3, 1.34, .62, .87, ...coral);
      front(4.34, 1.99, 2.16, .66, .23, '#3f4d59');
      front(4.46, 2.4, 1.68, .46, .14, '#fff8e7', null);
      front(4.62, 2.4, 1.54, .15, .43, '#fff8e7', null);
      box(2.24, 1.73, 1.3, 1.04, .83, .08, ...paper);
      classSeat(tools, 6, 3.54);
      break;
    case 'complaints':
      notices(tools);
      break;
    case 'portal':
      // A civic service desk with a freestanding touch terminal.
      chair(2.56, 1.02);
      reception(tools, .74, 1.98, blue);
      polygon([[1.94, 3.15, .78], [2.85, 3.15, 1.06], [3.76, 3.15, .78]], '#ffde95');
      for (let i = 0; i < 4; i++) front(2.13 + i * .42, 3.15, .39, .17, .35, '#fff4df', null);
      front(1.95, 3.15, .31, 1.8, .1, '#fff4df', null);
      box(5.46, 1.02, 0, 1.38, .87, .13, ...dark);
      box(5.75, 1.18, .13, .83, .54, 1.1, ...enamel);
      box(5.42, 1.21, 1.13, 1.47, .42, 1.04, ...dark);
      front(5.55, 1.64, 1.25, 1.21, .8, '#70dae0');
      front(5.74, 1.65, 1.44, .82, .2, '#256285', null);
      break;
  }
}
