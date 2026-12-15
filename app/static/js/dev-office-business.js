// Furniture shares the office grid, including circular details on vertical faces.
export function furnishBusiness(room, tools) {
  const { polygon, top, front, box, wood, metal, dark, paper, drawers, monitor, plant, chair, desk } = tools;
  const walnut = ['#b97b57', '#894f3d', '#683d37'];
  const gold = ['#ffe39a', '#e6ab52', '#a86d3b'];
  const ink = '#29394d';
  const white = '#fffae7';

  function disc(x, y, z, radius, color, edge = ink) {
    polygon(Array.from({length: 16}, (_, i) => {
      const a = i * Math.PI / 8;
      return [x + Math.cos(a) * radius, y, z + Math.sin(a) * radius];
    }), color, edge);
  }

  function sheet(x, y, z, width = .86, depth = 1.1) {
    top(x, y, z, width, depth, white, '#92775b');
    top(x + .09, y + .12, z, width * .43, .1, '#41828e', null);
    for (let i = 0; i < 3; i++) {
      top(x + .09, y + .32 + i * .16, z, width - .2, .05, '#93a3ac', null);
    }
  }

  function shelf(x, y, width, rows) {
    box(x, y, 0, width, .75, rows * .76 + .14, ...walnut);
    for (let r = 0; r < rows; r++) {
      const z = .11 + r * .76;
      front(x + .08, y + .76, z, width - .16, .68, '#493b3c');
      const colors = ['#6595ac', '#f1b15b', '#b8d4c1', '#d97658', '#60869b'];
      for (let i = 0; i < Math.floor((width - .18) / .26); i++) {
        const u = x + .1 + i * .26;
        front(u, y + .78, z, .24, .53 + (i % 3) * .05, colors[(r * 3 + i) % colors.length], '#53484a');
        front(u + .05, y + .79, z + .16, .14, .09, white, null);
      }
    }
  }

  function archiveBox(x, y, z) {
    box(x, y, z, 1.28, .98, .63, '#f5dfb7', '#ca9868', '#a67250');
    front(x + .27, y + .99, z + .13, .72, .35, white);
    front(x + .42, y + 1, z + .29, .42, .09, ink, null);
    box(x - .035, y - .035, z + .61, 1.35, 1.05, .14, ...paper);
  }

  switch (room) {
    case 'accounts':
      drawers(5.62, .4, 1.91);
      drawers(5.62, 1.72, 1.91);
      desk(.75, .65);
      monitor(3.47, .84);
      box(.95, .95, 1.07, 1.14, 1.29, .17, ...dark);
      top(1.04, 1.03, 1.25, .96, .25, '#a5e4bb');
      for (let r = 0; r < 3; r++) {
        for (let i = 0; i < 3; i++) top(1.07 + i * .32, 1.41 + r * .25, 1.26, .21, .16, i === 2 ? '#f6ac58' : '#dde9ee', null);
      }
      sheet(2.32, 1.14, 1.08);
      chair(3.55, 3.3);
      break;

    case 'banking':
      box(3.81, .42, 0, 2.61, 1.54, 2.2, ...metal);
      front(3.98, 1.98, .16, 2.27, 1.89, '#34485f');
      front(4.09, 2, .24, 2.05, 1.72, '#819bad');
      for (const z of [.48, 1.44]) front(5.97, 2.02, z, .24, .32, '#d1dfe2');
      disc(4.99, 2.04, 1.12, .69, '#435972');
      disc(4.99, 2.06, 1.12, .56, '#ccdee2');
      disc(4.99, 2.08, 1.12, .42, '#677d93');
      for (let i = 0; i < 4; i++) {
        const a = i * Math.PI / 2;
        disc(4.99 + .39 * Math.cos(a), 2.1, 1.12 + .39 * Math.sin(a), .085, white);
      }
      disc(4.99, 2.12, 1.12, .19, '#f0c876');
      box(.66, 1.18, 0, 2.76, 1.78, .98, ...walnut);
      front(.81, 2.98, .14, 2.42, .69, '#4c747b');
      box(.53, 1.09, .98, 3, 1.96, .14, ...wood);
      for (let i = 0; i < 3; i++) {
        const x = .81 + i * .8;
        box(x, 1.63, 1.12, .68, 1, .15 + .09 * i, '#a2d099', '#76a884', '#4f8275');
        top(x, 1.99, 1.28 + .09 * i, .68, .26, '#ffedba', null);
      }
      plant(6.04, 3.41);
      break;

    case 'receipts':
      shelf(4.1, .42, 2.53, 2);
      archiveBox(5.38, 2.1, 0);
      archiveBox(5.38, 2.1, .75);
      archiveBox(5.38, 3.32, 0);
      box(1.06, .78, 0, 2.52, 1.93, 1.23, ...metal);
      for (let i = 0; i < 2; i++) {
        front(1.17, 2.73, .12 + i * .53, 2.28, .46, '#c0d1da');
        front(1.92, 2.74, .39 + i * .53, .78, .09, ink);
      }
      box(1.06, .78, 1.23, 2.52, 1.93, .57, ...dark);
      box(1.06, .78, 1.8, 2.52, 1.93, .28, ...metal);
      top(1.24, .94, 2.09, 2.15, 1.14, '#d8e8e9');
      front(1.31, 2.72, 1.48, 1.94, .2, ink);
      front(2.71, 2.74, 1.83, .58, .16, '#99ecbf');
      sheet(1.46, 2.74, 1.48, 1.52, .89);
      break;

    case 'contracts':
      shelf(4.27, .43, 2.47, 3);
      shelf(1.11, .43, 2.94, 3);
      desk(.97, 1.54);
      top(1.34, 1.76, 1.09, 3.57, 1.42, '#285e5c');
      for (const x of [2.08, 3.17]) sheet(x, 1.93, 1.1, 1.06);
      polygon([[3.55,2.83,1.12],[4.39,2.24,1.12],[4.47,2.34,1.12],[3.6,2.92,1.12]], ink);
      box(1.46, 2.14, 1.1, .44, .49, .11, ...gold);
      box(1.54, 2.24, 1.21, .27, .27, .33, ...walnut);
      plant(5.99, 3.23);
      break;

    case 'finance':
      box(.72, .32, .63, 4.42, .19, 1.98, ...walnut);
      front(.85, .52, .77, 4.17, 1.7, '#203949');
      for (let i = 0; i < 4; i++) front(1.08, .54, 1.02 + .38 * i, 3.69, .03, '#496578', null);
      [.4, .76, .57, 1, 1.27].forEach((h, i) => {
        front(1.25 + i * .72, .56, 1.02, .41, h, i === 4 ? '#f9cd77' : '#73c7bc', null);
      });
      plant(5.85, 1.02);
      box(1.58, 1.45, 0, 3.97, 1.53, .94, ...walnut);
      front(1.77, 3, .12, 3.59, .71, '#6a4540');
      front(1.87, 3.01, .68, 3.4, .05, '#edc07c', null);
      box(1.28, 1.35, .94, 4.58, 1.78, .13, ...walnut);
      top(1.56, 1.57, 1.08, 3.93, 1.36, '#374b58');
      monitor(3.56, 1.62);
      sheet(2.09, 1.73, 1.1);
      break;
  }
}
