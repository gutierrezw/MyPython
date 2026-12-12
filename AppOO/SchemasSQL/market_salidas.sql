-- Historia de las filas que salen de market (BACKLOG 119). market borra la fila, y sin esta tabla no queda rastro
-- de que el símbolo estuvo ni de por qué salió. La validación de plan-valoracion.md § 9.3 cuenta los deslistados
-- como pérdida. account, symbol y lastPrice copian el tipo de market (SHOW CREATE TABLE market, 2026-12-12).
CREATE TABLE IF NOT EXISTS market_salidas (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    account    CHAR(10)    NOT NULL COMMENT 'Cuenta de la fila de market que salio',
    symbol     VARCHAR(50) NOT NULL,
    fecha      DATE        NOT NULL COMMENT 'Dia del borrado',
    motivo     VARCHAR(20) NOT NULL COMMENT 'deslistado o un motivo de _motivo_fuera_de_universo: preferente, otc, etf, sin_sector, no_maduro, fondo_cerrado',
    lastPrice  FLOAT       NULL     COMMENT 'Ultimo precio de market antes del borrado; NULL si la fila no tenia',
    INDEX idx_account_symbol (account, symbol)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='Salidas de market: la escribe MarketScreen.delete(motivo=...) en la misma transaccion que el borrado';
