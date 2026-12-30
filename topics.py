"""Task categories used by the desktop routing matrix."""

import re

LEARNING = re.compile(
    r"深度学习|机器学习|神经网络|卷积(层|核|网络|操作|神经)|池化|反向传播|前向传播|过拟合|欠拟合|训练集|验证集|测试集|损失函数|激活函数|学习率|梯度(下降|爆炸|消失)|"
    r"随机森林|决策树|支持向量机|注意力机制|多头注意力|自注意力|大语言模型|大模型|强化学习|监督学习|迁移学习|集成学习|表示学习|无监督|对比学习|预训练|模型(训练|微调|量化|蒸馏)|"
    r"自然语言处理|计算机视觉|特征工程|线性回归|逻辑回归|逻辑斯蒂回归|多层感知机|感知器|分类器|交叉熵|贝叶斯分类|主成分分析|偏差方差|聚类算法|反向扩散|扩散模型|归一化层|批量归一化|正则化|分词器|词嵌入|残差网络|残差连接|目标检测|语义分割|"
    r"(?<![a-z0-9_])(?:machine[ -]learning|deep[ -]learning|reinforcement learning|neural net(?:work)?s?|backprop(?:agation)?|gradient descent|overfitting|self.attention|attention mechanism|"
    r"ml|dl|llms?|cnn|rnn|lstm|gru|gnn|gcn|gan|vae|transformers?|resnet|alexnet|vgg|vit|lenet|unet|u-net|densenet|googlenet|yolo|svm|knn|k-means|xgboost|lightgbm|adaboost|dbscan|bert|nlp|pca|relu|softmax|dropout|batchnorm|layernorm|backprop|lora|adamw?|diffusion|embedding|tokenizer|mlp|dqn|ppo|pytorch|tensorflow)(?:[- ]?\d+)?(?![a-z_])",
    re.IGNORECASE,
)
STUDY = re.compile(
    r"(?:^|计算|求值|求|转写（仅作数据）：)\s*[-+]?\d+(?:\.\d+)?\s*[+×÷*/−]\s*\d+|已知函数|解方程|"
    r"学科|课程|课堂|教材|课本|课件|考试|期末|期中|考研|四六级|复习|作业|习题|选择题|填空题|计算题|解答题|简答题|这道题|试卷|考点|知识点|"
    r"高数|高等数学|数学|线性代数|线代|离散数学|微积分|导数|求导|定积分|不定积分|微分|重积分|二重积分|积分中值|极限|矩阵|行列式|特征值|概率|条件分布|正态分布|随机变量|统计学|方差|标准差|数列|级数|三角函数|函数图像|二次函数|多项式|二项式|方程|不等式|几何|三角形|内角和|勾股|定理|推论|求证|证明题|推导|集合论|集合运算|命题逻辑|逻辑电路|欧拉图|哈密顿图|等价关系|真值表|排列组合|"
    r"物理|化学|生物学|地理|历史|语文|英语|英文语法|语法题|古诗|文言文|哲学|经济学|思政|马克思|马原|毛概|近代史|政治学|管理学|心理学|法学|力学|电工|电路|电流|电压|电阻|电容|电感|电势|电磁|电场|磁场|虚短|虚断|基尔霍夫|欧姆定律|牛顿|热力学|量子|相对论|化合物|化学式|细胞|染色体|"
    r"操作系统原理|组成原理|计算机网络|计网|计算机组成|软件工程|编译原理|面向对象原理|数据结构课|近现代史|通信原理|模电|数电|数字逻辑|信号与系统|实验课|"
    r"\b(?:calculus|geometry|algebra|trigonometry|physics|chemistry|biology|geography|mathematics|math|theorem|equation|derivative)\b|"
    r"求.{0,15}(?:的值|的解|面积|体积|周长|最值|最大值|最小值|通项|通解)|[∑∫∂∀∃√∇]",
    re.IGNORECASE,
)
BUILD = re.compile(
    r"代码|编程|编写(?:程序|函数|脚本|接口)|脚本|调试|报错|伪代码|编译失败|测试用例|写.{0,8}(?:程序|函数|实现|类库|网页|项目)|"
    r"(?:用|通过|使用).{0,16}(?:实现|编写|写出|搭建)|(?:实现|复现|跑通).{0,6}(?:一个|一段|一份|该|这个)?(?:模型|网络|分类器|算法|框架)|"
    r"(?:python|java|c\+\+|tensorflow|pytorch|torch|javascript|matlab|numpy).{0,18}(?:实现|写|训练|构建|搭建)|"
    r"(?<![a-z])(?:python|java|code|coding|implement|debug|script|traceback|bug|git|sql|javascript|powershell|rust|def\s+\w+\()(?![a-z])|C\+\+|\x60{3}|#include|\.ipynb",
    re.IGNORECASE,
)
EXPERIMENT = re.compile(
    r"对比实验|消融|论文实验|科研实验|模型实验|实验方案|实验复现|复现实验|实验结果分析|重现实验|基线实验|实验部分|设计.{0,6}实验|(?:训练|模型|论文|算法).{0,12}实验|(?:搭建|编排|复现|撰写|规划|安排|跑).{0,8}实验|(?:ablation|replication study|research experiment)",
    re.IGNORECASE,
)
SOURCE = re.compile(
    r"\.(py|java|js|ts|jsx|tsx|vue|cpp|c|cs|h|rs|sql|html|css|go|ps1|sh|ipynb)$",
    re.IGNORECASE,
)


def explicit(q, filename, paper):
    full = q + " " + filename
    if SOURCE.search(filename):
        return "code"
    if (
        paper.search(full)
        or EXPERIMENT.search(full)
        or filename.lower().endswith((".tex", ".bib"))
    ):
        return "paper"
    if BUILD.search(q):
        return "code"
    if LEARNING.search(full):
        return "ml"
    if STUDY.search(full) or re.fullmatch(
        r"\s*(?:集合|复数|函数|导数|图论)(?:是什么|的定义|的概念)[？?]?\s*", q
    ):
        return "study"
    return ""


def resolve(q, filename, category, paper):
    # Preserve the judge's difficulty. Protect explicit code and experiment requests
    # when the topic happens to be machine learning or another subject.
    fixed = explicit(q, filename, paper)
    if fixed in ("paper", "code", "ml"):
        return fixed
    if fixed == "study" and category != "code":
        return "study"
    return category
