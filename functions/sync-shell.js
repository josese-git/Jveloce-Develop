const fs = require('fs');
const path = require('path');

fs.copyFileSync(
    path.resolve(__dirname, '..', 'Coches', 'detalle-app.html'),
    path.resolve(__dirname, 'detalle-app.html')
);
