from odoo import models, fields, api


class MywuTransactionLine(models.Model):
    _name = 'mywu.transaction.line'
    _description = 'WU İşlem Ödeme Satırı'
    _order = 'sequence, id'

    transaction_id = fields.Many2one(
        'mywu.transaction', string='İşlem',
        required=True, ondelete='cascade', index=True,
    )
    sequence = fields.Integer(string='Sıra', default=10)
    currency_id = fields.Many2one(
        'res.currency', string='Para Birimi', required=True,
    )
    amount = fields.Float(string='Tutar', digits=(16, 4))
    system_rate = fields.Float(
        string='Sistem Kuru (TRY)', digits=(16, 6),
    )
    parity = fields.Float(
        string='Parite', digits=(16, 6),
    )
    rate_override = fields.Float(
        string='Satır Kur Override', digits=(16, 6),
    )
    main_equivalent = fields.Float(
        string='Ana Birim Karşılığı', digits=(16, 4),
        compute='_compute_main_equivalent', store=True,
    )
    main_currency_id = fields.Many2one(
        related='transaction_id.currency_id',
        string='Ana Para Birimi', store=True,
    )
    transaction_type = fields.Selection(
        related='transaction_id.transaction_type',
        string='İşlem Tipi', store=True,
    )

    @api.depends('amount', 'parity', 'rate_override')
    def _compute_main_equivalent(self):
        for line in self:
            effective_rate = line.rate_override if line.rate_override else line.parity
            line.main_equivalent = (
                line.amount * effective_rate if effective_rate else 0.0
            )

    @api.onchange('currency_id')
    def _onchange_currency_id(self):
        if self.currency_id and self.transaction_id.currency_id:
            self._apply_rates()

    def _get_rate_func(self):
        """İşlem tipine göre kur fonksiyonunu döndürür."""
        RateModel = self.env['mywu.rate']
        if self.transaction_id.transaction_type == 'payout':
            return RateModel.get_buy_rate
        return RateModel.get_sell_rate

    def _apply_rates(self):
        main_currency = self.transaction_id.currency_id
        if not main_currency:
            return

        get_rate = self._get_rate_func()
        try_currency = self.env['res.currency'].search(
            [('name', '=', 'TRY')], limit=1,
        )

        if try_currency and self.currency_id == try_currency:
            main_rate = get_rate(main_currency.id)
            self.system_rate = 1.0
            self.parity = (1.0 / main_rate) if main_rate else 0.0
        elif self.currency_id == main_currency:
            rate = get_rate(self.currency_id.id)
            self.system_rate = rate
            self.parity = 1.0
        else:
            rate = get_rate(self.currency_id.id)
            main_rate = get_rate(main_currency.id)
            self.system_rate = rate
            self.parity = (rate / main_rate) if main_rate else 0.0

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for line in lines:
            if not line.system_rate and not line.parity:
                line._update_rates_stored()
        return lines

    def _update_rates_stored(self):
        for line in self:
            main_currency = line.transaction_id.currency_id
            if not line.currency_id or not main_currency:
                continue

            get_rate = line._get_rate_func()
            try_currency = self.env['res.currency'].search(
                [('name', '=', 'TRY')], limit=1,
            )

            vals = {}
            if try_currency and line.currency_id == try_currency:
                main_rate = get_rate(main_currency.id)
                vals['system_rate'] = 1.0
                vals['parity'] = (1.0 / main_rate) if main_rate else 0.0
            elif line.currency_id == main_currency:
                rate = get_rate(line.currency_id.id)
                vals['system_rate'] = rate
                vals['parity'] = 1.0
            else:
                rate = get_rate(line.currency_id.id)
                main_rate = get_rate(main_currency.id)
                vals['system_rate'] = rate
                vals['parity'] = (
                    (rate / main_rate) if main_rate else 0.0
                )

            if vals:
                line.write(vals)
