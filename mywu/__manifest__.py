{
    'name': 'MyWU — Western Union İşlem Yönetimi',
    'version': '19.0.1.1.0',
    'category': 'Accounting/Payment',
    'summary': 'Western Union gönderim/ödeme, çoklu döviz, kur takibi ve kâr/zarar raporlama',
    'author': 'BC Development',
    'website': 'https://bcdevs.net',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
    ],
    'data': [
        'security/mywu_security.xml',
        'security/ir.model.access.csv',
        'data/mywu_sequence_data.xml',
        'data/mywu_currency_data.xml',
        'wizard/mywu_converter_views.xml',
        'wizard/mywu_cash_summary_views.xml',
        'views/mywu_rate_views.xml',
        'views/mywu_transaction_views.xml',
        'views/mywu_menu_views.xml',
        'report/mywu_transaction_report.xml',
        'report/mywu_transaction_template.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'mywu/static/src/scss/mywu_theme.scss',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
}
