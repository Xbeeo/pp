# -*- coding: utf-8 -*-
{
    'name': 'MS Direct Print Report',

    'summary': """ MS Direct Print Report """,

    'description': """
               MS Direct Print Report
    """,

    'author': 'Musadiq Fiaz',

    'website': 'www.linkedin.com/in/musadiq-fiaz',

    'category': 'Tools',

    'version': '19.0.1.0.0',

    'depends': ['web'],

    'data': [
        'views/ir_actions_report.xml',
    ],

    'assets': {
        'web.assets_backend': [
            'ms_direct_print_report/static/src/js/PdfOptionsModal.js',
            'ms_direct_print_report/static/src/js/qwebactionmanager.js',
            'ms_direct_print_report/static/src/**/*.xml'
        ]
    },

    'installable': True,

    'license': 'LGPL-3',

}
