UPDATE bdinv.order_trader
SET status = 'Cancelled'
WHERE account = '<cuenta_ib>'
    AND status IN ('PreSubmitted', 'Submitted', 'New')
    AND orderType = 'STP LMT';