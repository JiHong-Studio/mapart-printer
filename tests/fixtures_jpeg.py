# -*- coding: utf-8 -*-
"""JPEG 测试样本（base64 内嵌，仓库里不放二进制文件）。

样本由 libvips / sharp 生成，``rgba`` 是**参考解码器**的输出 ——
用它来独立校验我们手写的解码器，而不是「我们自己解出什么就断言什么」。
纯 Python 解码器与参考实现之间允许 ±3 的取整差异（IDCT 常数与整数化
方式不同），所以断言用容差而不是逐像素相等。

每个样本：``jpeg`` = 图片字节的 base64；``rgba`` = 参考解码结果的 RGBA base64。
"""


#: 16x16 4:4:4 baseline：IDCT / 反量化 / YCbCr 转换的基准样本
BASELINE_444 = {
    'width': 16,
    'height': 16,
    'jpeg': (
        '/9j/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEY'
        'Gh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4e'
        'Hh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAARCAAQABADAREAAhEBAxEB/8QA'
        'HwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQID'
        'AAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6'
        'Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm'
        'p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QA'
        'HwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC'
        'AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5'
        'OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOk'
        'paanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oA'
        'DAMBAAIRAxEAPwDxzQPCKhRiAbFHRfuD6/3j0r67FZnTVNqMV7OC+y/3avquZq7qST5dEkm9'
        'I8srowyDOnda6/j/AMA9C8P+EiGj+U5xwSuSf91ew46mvn8TnDjOF6jbS0binJ9vZ0/hjGSj'
        'ZylFJt68rV3+15BnOi/r72d9oPhL7jeURk/KSv6Kv5cmvmcbm+1V3TbfK2r7bqnTd0k0o+9K'
        '2/v2k1I/jjIM62V/682eg6D4Szx5e7sw7kf7TdunSvm8Zml/aQT5ltJX95xWj9rUfMo2UXeK'
        '1SfLK8feP23IM6+HX+vJH//Z'
    ),
    'rgba': (
        'AAMA/wwAG/8bAGf/NQuR/zwLm/9UAM//aAYf/34ASP+KAFb/mwOw/6QA2v+4ANn/vgsh/9wH'
        'Sf/uAIj//giZ/wAHSP8WGn7/KRXE/zUBz/89DQP/Vwoq/2sRaP91HY7/ehGr/5gD4f+wFR3/'
        'xA42/8kHXv/jFpn/9A/O//8H/P8BLZD/FRzc/ysT2f8zIir/Qx9P/1YlZv9sJqP/cyGn/4U7'
        'AP+SJC3/pRRV/8Qfh//QHcH/3hzV/+szAP/8IjL/Bivr/wo+EP8fNC//Ly14/0pCqf9UNsj/'
        'bB///3c3Hv+GI0D/mTdo/689tv++Nd3/xEcA/9MsNv/qK1b//y+V/wRGIv8IP2b/HU2P/y9F'
        'm/9KO8j/VEgi/2lMPP9zSmr/hUCd/5xJvf+uOP//skUc/8k2SP/pQX//+0bT//ZG1f8AV3z/'
        'E1Wp/yxStf8zYgD/Q1Qn/1NQV/9nVIz/bU62/4tX5/+PXTj/o1Ij/7dOU//TXZf/4Vy3//BK'
        '6v/3ZAf/AGrA/xdV9P8obBn/NVpt/z9kdP9ZcZ3/aWC7/3FuA/+CbDP/kF9Y/7NteP/DbLr/'
        'ymfe/8JxCP/laSP//2Jv/w50Hv8PeS//EntT/y+Dn/9Ec8v/YGrl/2x8JP96cFX/iXhc/550'
        'vv+2dNX/tnkO/89wLv/lblr//Hua//l3s/8Ef2v/EImE/xuDtv83hNz/P5Ic/1eMPP9lhGL/'
        'd4yP/4aOvP+hgOj/sIsg/72DOf/Df37/5ZO3//F/1//1lAD/AKGY/xWR2f8vqwD/PJUn/z+O'
        'TP9UmIH/apPJ/3qR3/+Qngv/l5pL/6Cbc//AqZf/zpi6/+OJ4f/tmSX/+pFQ/wio4v8HryT/'
        'Gp1P/zSgk/9MtqL/VKXU/2S8Dv9yqTH/gqZO/5irjf+up7f/wJrv/8avIf/crjT/77BR//+w'
        'nf8LukP/B7Nn/x3Cmv8zxLX/TLXs/0u6Hv9itFL/db5l/33Gj/+asNf/tsgC/7+5Jf/BtkP/'
        '1Lx8//C3vf//r+z/AsuH/xPQpv8ryeT/L9IV/0bDS/9YwWT/b9OL/3HMzf+Uu///lNER/6fA'
        'WP+/03L/z9u3/9PHy//q2gD//8Yr/wHXz/8N8gD/H9oz/yvPX/9C42//WuG4/27U2f9y4w3/'
        'juBN/5XcZP+r3Z7/v9jF/9PUzv/a5R//7d1U//rcbv8A7yj/C+s9/yHrff85+qv/Ou7T/0P/'
        'EP9e7i3/g+Zl/4Hvf/+Y7q3/tefk/7r3Bv/M5kX/2+Rl//T2if/48cf/A/tx/xP/mv8j/7P/'
        'PfTy/0L/EP9W+0n/Y/aD/3X/lf+O99n/kf8B/6f9Hv+y+Fn/zP+n/9f/qf/07eP///8R/w=='
    ),
}

#: 与 BASELINE_444 同源、同参数，只把编码换成 progressive；两者的解码结果应当**逐像素一致**
PROGRESSIVE_444 = {
    'width': 16,
    'height': 16,
    'jpeg': (
        '/9j/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEY'
        'Gh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4e'
        'Hh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wgARCAAQABADAREAAhEBAxEB/8QA'
        'FQABAQAAAAAAAAAAAAAAAAAABgX/xAAXAQEBAQEAAAAAAAAAAAAAAAAFBgMH/9oADAMBAAIQ'
        'AxAAAAEavmhPtr5nG0Jtv//EABYQAQEBAAAAAAAAAAAAAAAAAAQAA//aAAgBAQABBQLAkclg'
        'SwJf/8QAFhEBAQEAAAAAAAAAAAAAAAAABAAx/9oACAEDAQE/AQNgMgNgNy//xAAoEQABAQYF'
        'AwUAAAAAAAAAAAABIQACAwQRMSIyUYGREkJSYoKhweL/2gAIAQIBAT8BizLvSgwjTLv5G31Q'
        'tEnKEYvhfa7YA0uRw0ab7uPy7wp3VWjTWYX11p6nlpa2xRW//8QAFhABAQEAAAAAAAAAAAAA'
        'AAAAADEB/9oACAEBAAY/AoxEf//EAB4QAAEDBAMAAAAAAAAAAAAAAAEAIVERMbHhcYGh/9oA'
        'CAEBAAE/IR0iIttOM8wFaPRsBcydlf/aAAwDAQACAAMAAAAQso//xAAeEQABBAEFAAAAAAAA'
        'AAAAAAABABEh8GExUZGh4f/aAAgBAwEBPxAziZ78UYvJWkHuSt5cBf/EABoRAQEBAQEBAQAA'
        'AAAAAAAAAAERITEAQVH/2gAIAQIBAT8QEgI/WLpRUHgAXNB5q0oYoV+fAIQCu0V5uirSXnRK'
        'Ahwd5R5SLHBdDG0QKjQdPH//xAAfEAABBAEFAQAAAAAAAAAAAAABABEhMUFRYXGRobH/2gAI'
        'AQEAAT8QEBhaqnnVSKJDtBLifgIsrLQ5kfHRJTsbAZI8Kpf/2Q=='
    ),
    'rgba': (
        'AAMA/wwAG/8bAGf/NQuR/zwLm/9UAM//aAYf/34ASP+KAFb/mwOw/6QA2v+4ANn/vgsh/9wH'
        'Sf/uAIj//giZ/wAHSP8WGn7/KRXE/zUBz/89DQP/Vwoq/2sRaP91HY7/ehGr/5gD4f+wFR3/'
        'xA42/8kHXv/jFpn/9A/O//8H/P8BLZD/FRzc/ysT2f8zIir/Qx9P/1YlZv9sJqP/cyGn/4U7'
        'AP+SJC3/pRRV/8Qfh//QHcH/3hzV/+szAP/8IjL/Bivr/wo+EP8fNC//Ly14/0pCqf9UNsj/'
        'bB///3c3Hv+GI0D/mTdo/689tv++Nd3/xEcA/9MsNv/qK1b//y+V/wRGIv8IP2b/HU2P/y9F'
        'm/9KO8j/VEgi/2lMPP9zSmr/hUCd/5xJvf+uOP//skUc/8k2SP/pQX//+0bT//ZG1f8AV3z/'
        'E1Wp/yxStf8zYgD/Q1Qn/1NQV/9nVIz/bU62/4tX5/+PXTj/o1Ij/7dOU//TXZf/4Vy3//BK'
        '6v/3ZAf/AGrA/xdV9P8obBn/NVpt/z9kdP9ZcZ3/aWC7/3FuA/+CbDP/kF9Y/7NteP/DbLr/'
        'ymfe/8JxCP/laSP//2Jv/w50Hv8PeS//EntT/y+Dn/9Ec8v/YGrl/2x8JP96cFX/iXhc/550'
        'vv+2dNX/tnkO/89wLv/lblr//Hua//l3s/8Ef2v/EImE/xuDtv83hNz/P5Ic/1eMPP9lhGL/'
        'd4yP/4aOvP+hgOj/sIsg/72DOf/Df37/5ZO3//F/1//1lAD/AKGY/xWR2f8vqwD/PJUn/z+O'
        'TP9UmIH/apPJ/3qR3/+Qngv/l5pL/6Cbc//AqZf/zpi6/+OJ4f/tmSX/+pFQ/wio4v8HryT/'
        'Gp1P/zSgk/9MtqL/VKXU/2S8Dv9yqTH/gqZO/5irjf+up7f/wJrv/8avIf/crjT/77BR//+w'
        'nf8LukP/B7Nn/x3Cmv8zxLX/TLXs/0u6Hv9itFL/db5l/33Gj/+asNf/tsgC/7+5Jf/BtkP/'
        '1Lx8//C3vf//r+z/AsuH/xPQpv8ryeT/L9IV/0bDS/9YwWT/b9OL/3HMzf+Uu///lNER/6fA'
        'WP+/03L/z9u3/9PHy//q2gD//8Yr/wHXz/8N8gD/H9oz/yvPX/9C42//WuG4/27U2f9y4w3/'
        'juBN/5XcZP+r3Z7/v9jF/9PUzv/a5R//7d1U//rcbv8A7yj/C+s9/yHrff85+qv/Ou7T/0P/'
        'EP9e7i3/g+Zl/4Hvf/+Y7q3/tefk/7r3Bv/M5kX/2+Rl//T2if/48cf/A/tx/xP/mv8j/7P/'
        'PfTy/0L/EP9W+0n/Y/aD/3X/lf+O99n/kf8B/6f9Hv+y+Fn/zP+n/9f/qf/07eP///8R/w=='
    ),
}

#: 32x24 4:2:0 progressive：色度下采样 + 逐次逼近的综合样本
PHOTO_420 = {
    'width': 32,
    'height': 24,
    'jpeg': (
        '/9j/2wBDAAQDAwMDAgQDAwMEBAQFBgoGBgUFBgwICQcKDgwPDg4MDQ0PERYTDxAVEQ0NExoT'
        'FRcYGRkZDxIbHRsYHRYYGRj/2wBDAQQEBAYFBgsGBgsYEA0QGBgYGBgYGBgYGBgYGBgYGBgY'
        'GBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBj/wgARCAAYACADASIAAhEBAxEB/8QA'
        'GwAAAQQDAAAAAAAAAAAAAAAAAAEDBgcCBAX/xAAXAQEBAQEAAAAAAAAAAAAAAAAGBwME/9oA'
        'DAMBAAIQAxAAAAGalasbIpDhXGzyBrPUCCngvBSZx//EABsQAQACAwEBAAAAAAAAAAAAAAMC'
        'EgQFESEB/9oACAEBAAEFAgzYVfPhV8+NgzY2Jkq7JxUS2PJOlr/E1niav0db87//xAAaEQAB'
        'BQEAAAAAAAAAAAAAAAAEAAECAzEF/9oACAEDAQE/AauDBxtUuLXEnVE+5hNUj7nL1f/EAB4R'
        'AAEEAQUAAAAAAAAAAAAAAAMAAQIEBRESFCEi/9oACAECAQE/AcgAVd9kHVfAvc7dc0prPt1V'
        'PMVfWK//xAAWEAEBAQAAAAAAAAAAAAAAAAAAMSD/2gAIAQEABj8CVdRER//EABkQAQEBAQEB'
        'AAAAAAAAAAAAAAEAITERQf/aAAgBAQABPyEg0jLE9YkjYXTLesn6vH7CwTQWCP/aAAwDAQAC'
        'AAMAAAAQDajj/8QAGBEAAwEBAAAAAAAAAAAAAAAAACFBARH/2gAIAQMBAT8Q6PYEGhQkbLP/'
        'xAAYEQADAQEAAAAAAAAAAAAAAAAAESEBMf/aAAgBAgEBPxDoAbT4Z1GjC1H/xAAcEAACAQUB'
        'AAAAAAAAAAAAAAAAAVERITGRwUH/2gAIAQEAAT8QhyE14STwSWe5ESEVQu98xJ1Sg8DlyKs6'
        'NCXbo//Z'
    ),
    'rgba': (
        'h9GU/5TVm/+o2Kj/udiv/8jXuv/V2MP/3drL/+Dazv/j2tP/4tvT/97a0f/T2cv/x9rH/7ba'
        'wP+i2Lb/kNiq/3/anf9s24//V9mB/0bbd/842mr/K9ld/yTYUP8i2kj/Idg+/yTYN/8q2Tb/'
        'N9k1/0XYMv9U1jT/aNc6/3TcQf+Jz5n/ltSh/6nWq/+71rX/y9W9/9jWx//f2c3/4tfR/+HW'
        '0P/h1tD/3dbO/9PVyP/E1cL/tda7/6LUsf+P1KX/fdWY/2vViv9W1X7/RdVz/zbXZ/8r1Vr/'
        'JNRN/yLVRf8h1T7/I9U3/yvVNv821jT/RNQ0/1TUN/9o1T7/dNhC/4jJn/+Vzab/qs+w/7nP'
        'uP/KzsD/19DI/97Qzf/i0ND/4tDQ/+LQzv/cz8n/0s7C/8bPvP+1z7L/oc2p/4/NnP99zY7/'
        'ac6C/1bMdv9Gzmz/Ns5f/yrOU/8jzUn/Ic5B/x/NOv8jzTb/Kc40/zXONv9EzTf/VMs7/2jN'
        'Q/900Ef/h72l/5TBrP+owrX/uMG8/8fBwf/Vwsj/3cPM/+HDzf/hw8v/4cTI/9vDwf/Qwrn/'
        'xMOx/7TDpv+hwZz/j8GQ/3vBgv9pwXX/Vr9q/0TAYP81wVb/KMFM/yHAQv8fwDz/HsA2/yLA'
        'Nf8owTX/NMI4/0PBPP9TwEH/Z8BI/3TFT/+Grq7/lLG1/6iyvP+4scH/yLDG/9Syy//bs83/'
        '37PK/9+yxv/esr//2rG3/8+wrf/CsKL/sbGX/5+wjP+MsID/ea9z/2evZv9Srlv/Qq9S/zOw'
        'Sv8nr0H/IK44/x6wNP8esDP/ILA0/yexN/8ysjv/QbFB/1GwSP9msVL/c7ZZ/4eauP+Tnr7/'
        'p5/G/7idyP/Incv/057M/9yfy//gn8f/4J/B/9+fuf/bnq7/z5yh/8Kdlf+xn4n/oJ1+/4yd'
        'cf96m2T/aJxa/1SaUf9EnEj/NJ1B/yicOf8hnDT/Hpwx/x2cMf8fnDT/JZ05/zGfQP9AnEn/'
        'UpxR/2WeWv9xoWP/hoK//5KGxv+mh8v/t4XM/8aEzP/Thsz/24bJ/9+Hw//hh7r/4Iiw/9uG'
        'o//PhZT/woaI/7KIfP+ghm//jIZk/3yFWP9ohU3/VoRE/0aFP/81hjn/KYcz/yGFL/8fhTH/'
        'HYQx/x6FNv8khj3/MIZH/0CEUf9RhFv/ZIVm/3GJb/+Hbcj/k3DM/6dx0f+4cdH/yG7O/9Vx'
        'y//ecsf/4nK+/+Nwsf/hcKT/3G+Y/9FviP/Cbnv/snFv/6BvYf+Nb1f/fG9M/2lvQ/9Wbjz/'
        'Rm83/zZwM/8pbzD/Im4u/x5uMf8gcTf/IW89/yhwSP8ycVL/Q29e/1Jvav9mcXX/cnV+/4hX'
        'zP+VWtD/qFrS/7hZ0f/JWMz/11nF/95avf/iWbH/5Fqn/+Jamv/dWYv/1Fp//8dbc/+0WmT/'
        'olhX/5BaTv98WEL/aVg6/1dYNv9HWTH/Nlsw/ypZLf8lWTL/Ilo3/yFZPv8jWkf/KVtS/zNb'
        'Xf9CWWn/VVp3/2hchP90Xoz/iUXO/5VHz/+oSND/uEfN/8tGxv/XSL7/30m0/+JIqP/lR5v/'
        '40eO/99HgP/VSHP/yEln/7VIW/+iR1D/kUdG/31HO/9rSDX/V0Yy/0ZIMP82SDD/Kkcx/yVH'
        'N/8iRz//IEZH/yNIUf8pSF3/M0dq/0NHd/9TSIT/Z0mR/3JMmf+GNMf/kzfK/6U4yf+2N8T/'
        'xzW6/9U3sP/cOab/4DiX/+M3if/gN3z/2zZw/9I3Y//EOVr/szdP/6A2RP+ONz3/ezc2/2g3'
        'Mv9VNy//RDcv/zU4Mf8oNjb/IjY9/x82Rv8eNlL/IDZd/yY4av8vN3b/PzeE/1E3kP9lOZv/'
        'bzqi/4YrxP+SLsT/pS/B/7Ytuf/HLa//0y6k/9wvmP/gL4n/4C54/94ubP/bLWL/0C5X/8Mu'
        'Tv+yLkX/oC0+/40tOP95LjP/Zi4x/1QtMP9DLzH/NC82/yYtPf8hLUf/Hy1S/x8tXv8iLWv/'
        'Ji53/zEuhf8/LZH/UC6e/2IvqP9uMq7/hSe7/5Equv+kK7j/tSmu/8Uqov/SK5X/2iuG/90r'
        'd//fK2r/3Cpc/9koUv/OKUv/wilF/7EpPf+eKDb/jSkz/3YpMf9jKjP/USky/0AqN/8xKjz/'
        'JSlG/yAnUf8dKF7/HShq/yApeP8lKoX/LyqR/z0pnP9OKqj/YCqz/2wtuf+EJbP/jymz/6Mp'
        'r/+zKaP/xCiW/9Epif/ZKnn/3Clq/98qXf/cKVH/1yhJ/84nQf/AKD3/sCc3/54mMP+MKDL/'
        'dSgy/2EnNf9QJzf/Pyg8/zEoQ/8kKE3/HyZa/xwnaf8cJ3f/HieE/yYpkv8uKZ3/PSin/00p'
        'sf9fKbv/aivA/4Yqr/+SLa//pS2p/7Usnv/GK5D/0S2D/9kucv/cLmH/3y9W/98uS//YLEL/'
        'zyw9/8MtOf+yLDX/oCsx/40sM/92LTj/Yy07/1EsPf9BLkT/My5O/ygsWf8jLGf/ICx2/yAr'
        'hP8hLZH/KC6e/zIuqf9BLbP/UC29/2Muxv9tMMv/hzSo/5M3pv+mN57/tjaT/8c2g//TN3b/'
        '2zhn/983WP/iOU7/3zhC/9k2O//QNjb/wjY1/7I2NP+gNDH/jjY1/3k2Pf9kNkH/UjZF/0M3'
        'T/8zN1r/KDZl/yI2c/8gNoH/HjaQ/yE3nf8oN6r/Mje1/0E3vv9SN8T/ZDjL/2860P+JRJ3/'
        'k0WZ/6VFjf+2RoD/x0Zv/9JGYf/bR1f/4UhL/+BFQP/fRjj/20Yy/9FGL//BRy//sEYw/6BE'
        'Nf+ORTz/d0RB/2ZGS/9SRFH/QkRb/zJGa/8nR3b/IEeC/xxGjv8cRpr/Hkao/yRGtP8wRsD/'
        'QEXF/1FGyf9kRsr/bUjM/4hWk/+SV43/pVmA/7dZcf/IWWL/1FhW/9xYTP/iWkT/4lg7/+FY'
        'NP/bWC7/0lku/8NZMf+xWTX/oFY7/45XQ/97V0v/aFlW/1dXX/9EVmr/NFh6/ydahf8hWo//'
        'HFmY/xxapf8gWbL/JVm//zBYx/9BWMz/UlnO/2ZZy/9vW8z/iWuH/5Nsgf+lbHP/t2xm/8ds'
        'Wf/UbE//3W1H/+JtQf/ibDr/4Ww2/9ttMv/RbTL/w243/7NtPP+ga0P/j2xO/3xsVf9qbmD/'
        'WGxr/0Zsd/81bYT/Km6R/yRum/8ebqP/H26w/yBuuf8nbcP/Mm3L/0Jszv9Ubs//Z23L/3Bv'
        'zP+JgHf/koJy/6WDZ/+3g1v/yIJP/9ODRv/cg0H/4YM9/+ODOf/ggzb/3II0/9GCN//Dgj7/'
        'soJE/6CATf+Pglj/e4Ff/2mCbP9WgXf/RYGC/zWDkP8pg5v/IoOk/x2CrP8eg7f/IIK//yeC'
        'yP8zgs3/QoHO/1OBzP9mg8f/cIXI/4iZZf+RmmH/pJtY/7acT//Hm0T/05s8/9ubOv/hmzn/'
        '4po2/9+ZN//bmTj/0Zo9/8ObRv+xmk7/oZlY/4+aYv95mGz/aJp3/1aag/9FmI7/NJqc/ymb'
        'pv8hmq//HZm1/x6avv8hmsX/KJrO/zKaz/9Dmcz/U5rI/2Wawv9wnMH/h61a/5GuVP+krk3/'
        'tq9E/8ivO//TrzX/2682/+GvNv/irjj/4K04/9qtOv/QrkL/wq5N/7KuV/+grGD/j61t/3uu'
        'dv9or4P/V66O/0atmv81rqn/Kq6y/yOtuP8erb7/Hq7G/yKvy/8prtH/M67Q/0Sty/9TrcX/'
        'Z6++/3CwvP+JvFP/kr5N/6a/R/+2wD3/yL82/9W+Mv/evzP/4r42/+S+Of/ivTv/3L1A/9O+'
        'Sf/FvlT/tb9f/6S9av+Rv3f/fL6B/2m/jv9Zv5r/R7+m/ze/tf8tv77/Jb7D/yC8yP8hvs3/'
        'I77Q/yu+0v81vtD/RLzK/1W+wv9ov7n/cMC1/43IUv+Yyk//qstG/73MP//Nyzj/2so2/+LK'
        'Nv/myjr/6ss9/+bKQv/iykb/2MpP/8nLXf+5y2f/qcl0/5fLgP+Ayov/bsyY/13LpP9LzLD/'
        'Pcu//zDLx/8qycz/JcjP/yXJ0/8nydb/L8jW/znJ1P9IyMv/WMnD/2zKuv90zLb/'
    ),
}

#: 16x16 单分量（真灰度）baseline
GRAY_BASELINE = {
    'width': 16,
    'height': 16,
    'jpeg': (
        '/9j/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwg'
        'IyYnKSopGR8tMC0oMCUoKSj/wAALCAAQABABAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAEC'
        'AwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEI'
        'I0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZn'
        'aGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJ'
        'ytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APKPBui/6v5a928G6L/q'
        '/lrlPBui/wCr+WvYIJbHwv4bvtb1U7LKxhaaTBUM2Bwi7iAWY4VRkZJA71//2Q=='
    ),
    'rgba': (
        'AAAA/woKCv8XFxf/IiIi/ysrK/82Njb/Q0ND/01NTf9ZWVn/YmJi/29vb/96enr/g4OD/46O'
        'jv+cnJz/paWl/wYGBv8PDw//HR0d/ygoKP8xMTH/PDw8/0lJSf9SUlL/Xl5e/2hoaP91dXX/'
        'gICA/4mJif+UlJT/oaGh/6urq/8ODg7/FxcX/yUlJf8wMDD/OTk5/0RERP9RUVH/Wlpa/2Zm'
        'Zv9wcHD/fX19/4iIiP+RkZH/nJyc/6mpqf+zs7P/FRUV/x8fH/8sLCz/Nzc3/0BAQP9LS0v/'
        'WFhY/2JiYv9ubm7/d3d3/4SEhP+Pj4//mJiY/6Ojo/+xsbH/urq6/xwcHP8lJSX/MzMz/z4+'
        'Pv9HR0f/UlJS/19fX/9oaGj/dHR0/35+fv+Li4v/lpaW/5+fn/+qqqr/t7e3/8HBwf8jIyP/'
        'LS0t/zo6Ov9FRUX/Tk5O/1lZWf9mZmb/cHBw/3x8fP+FhYX/kpKS/52dnf+mpqb/sbGx/7+/'
        'v//IyMj/Kysr/zU1Nf9CQkL/TU1N/1ZWVv9hYWH/bm5u/3h4eP+EhIT/jY2N/5qamv+lpaX/'
        'rq6u/7m5uf/Hx8f/0NDQ/zExMf86Ojr/SEhI/1NTU/9cXFz/Z2dn/3R0dP99fX3/iYmJ/5OT'
        'k/+goKD/q6ur/7S0tP+/v7//zMzM/9bW1v84ODj/QkJC/09PT/9aWlr/Y2Nj/25ubv97e3v/'
        'hYWF/4qKiv+mpqb/oKCg/7Kysv+7u7v/vr6+/9zc3P/W1tb/Pj4+/0hISP9VVVX/YGBg/2lp'
        'af90dHT/gYGB/4uLi/+cnJz/mpqa/6ioqP/AwMD/wsLC/9/f3//S0tL/5ubm/0ZGRv9QUFD/'
        'XV1d/2hoaP9xcXH/fHx8/4mJif+Tk5P/oaGh/6Ojo/++vr7/xcXF/8XFxf/IyMj/4+Pj/+np'
        '6f9NTU3/V1dX/2RkZP9vb2//eHh4/4ODg/+QkJD/mpqa/6mpqf+ysrL/sbGx/76+vv/j4+P/'
        '3d3d/+fn5//w8PD/VFRU/15eXv9ra2v/dnZ2/39/f/+Kior/l5eX/6Ghof+kpKT/w8PD/8TE'
        'xP/Ozs7/zc3N/+Pj4//w8PD//Pz8/1tbW/9lZWX/cnJy/319ff+Ghob/kZGR/56env+oqKj/'
        'tra2/7e3t//IyMj/4ODg/9vb2//g4OD/9/f3/wAAAP9jY2P/bW1t/3p6ev+FhYX/jo6O/5mZ'
        'mf+mpqb/sLCw/8DAwP+9vb3/0NDQ/9zc3P/o6Oj/8/Pz//7+/v8GBgb/aWlp/3Nzc/+AgID/'
        'i4uL/5SUlP+fn5//rKys/7a2tv/AwMD/0NDQ/9LS0v/g4OD/8/Pz//Hx8f8HBwf/Dw8P/w=='
    ),
}

#: 16x16 单分量（真灰度）progressive
GRAY_PROGRESSIVE = {
    'width': 16,
    'height': 16,
    'jpeg': (
        '/9j/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwg'
        'IyYnKSopGR8tMC0oMCUoKSj/wgALCAAQABABAREA/8QAFQABAQAAAAAAAAAAAAAAAAAABgX/'
        '2gAIAQEAAAABJu5TD//EABgQAAMBAQAAAAAAAAAAAAAAAAADBAEC/9oACAEBAAEFAo0kaSNJ'
        'm8Szf//EABkQAAIDAQAAAAAAAAAAAAAAAAABAgMRMv/aAAgBAQAGPwJCETut4gtZ/8QAGxAA'
        'AgMAAwAAAAAAAAAAAAAAAAERMVEhQWH/2gAIAQEAAT8hzGYzHFM3VL8U9ukf/9oACAEBAAAA'
        'EM//xAAZEAEBAAMBAAAAAAAAAAAAAAABEQAQIUH/2gAIAQEAAT8Q2AA4fMCIHLAUgUqh7n//'
        '2Q=='
    ),
    'rgba': (
        'AAAA/woKCv8XFxf/IiIi/ysrK/82Njb/Q0ND/01NTf9ZWVn/YmJi/29vb/96enr/g4OD/46O'
        'jv+cnJz/paWl/wYGBv8PDw//HR0d/ygoKP8xMTH/PDw8/0lJSf9SUlL/Xl5e/2hoaP91dXX/'
        'gICA/4mJif+UlJT/oaGh/6urq/8ODg7/FxcX/yUlJf8wMDD/OTk5/0RERP9RUVH/Wlpa/2Zm'
        'Zv9wcHD/fX19/4iIiP+RkZH/nJyc/6mpqf+zs7P/FRUV/x8fH/8sLCz/Nzc3/0BAQP9LS0v/'
        'WFhY/2JiYv9ubm7/d3d3/4SEhP+Pj4//mJiY/6Ojo/+xsbH/urq6/xwcHP8lJSX/MzMz/z4+'
        'Pv9HR0f/UlJS/19fX/9oaGj/dHR0/35+fv+Li4v/lpaW/5+fn/+qqqr/t7e3/8HBwf8jIyP/'
        'LS0t/zo6Ov9FRUX/Tk5O/1lZWf9mZmb/cHBw/3x8fP+FhYX/kpKS/52dnf+mpqb/sbGx/7+/'
        'v//IyMj/Kysr/zU1Nf9CQkL/TU1N/1ZWVv9hYWH/bm5u/3h4eP+EhIT/jY2N/5qamv+lpaX/'
        'rq6u/7m5uf/Hx8f/0NDQ/zExMf86Ojr/SEhI/1NTU/9cXFz/Z2dn/3R0dP99fX3/iYmJ/5OT'
        'k/+goKD/q6ur/7S0tP+/v7//zMzM/9bW1v84ODj/QkJC/09PT/9aWlr/Y2Nj/25ubv97e3v/'
        'hYWF/4qKiv+mpqb/oKCg/7Kysv+7u7v/vr6+/9zc3P/W1tb/Pj4+/0hISP9VVVX/YGBg/2lp'
        'af90dHT/gYGB/4uLi/+cnJz/mpqa/6ioqP/AwMD/wsLC/9/f3//S0tL/5ubm/0ZGRv9QUFD/'
        'XV1d/2hoaP9xcXH/fHx8/4mJif+Tk5P/oaGh/6Ojo/++vr7/xcXF/8XFxf/IyMj/4+Pj/+np'
        '6f9NTU3/V1dX/2RkZP9vb2//eHh4/4ODg/+QkJD/mpqa/6mpqf+ysrL/sbGx/76+vv/j4+P/'
        '3d3d/+fn5//w8PD/VFRU/15eXv9ra2v/dnZ2/39/f/+Kior/l5eX/6Ghof+kpKT/w8PD/8TE'
        'xP/Ozs7/zc3N/+Pj4//w8PD//Pz8/1tbW/9lZWX/cnJy/319ff+Ghob/kZGR/56env+oqKj/'
        'tra2/7e3t//IyMj/4ODg/9vb2//g4OD/9/f3/wAAAP9jY2P/bW1t/3p6ev+FhYX/jo6O/5mZ'
        'mf+mpqb/sLCw/8DAwP+9vb3/0NDQ/9zc3P/o6Oj/8/Pz//7+/v8GBgb/aWlp/3Nzc/+AgID/'
        'i4uL/5SUlP+fn5//rKys/7a2tv/AwMD/0NDQ/9LS0v/g4OD/8/Pz//Hx8f8HBwf/Dw8P/w=='
    ),
}
