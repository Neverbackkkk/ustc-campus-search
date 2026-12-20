# USTC 校园文件搜索

[在线演示](https://neverbackkkk.github.io/ustc-campus-search-demo/) · [演示仓库](https://github.com/Neverbackkkk/ustc-campus-search-demo) · [GitHub 主页](https://github.com/Neverbackkkk)

输入关键词，按来源和格式筛选，点标题打开学校官网原文。这个版本收录了 10 份校内资料的标题、链接和简短摘要，可以试试“学生医疗报销”“校园网络使用”或“数学培养方案”。

## 本地运行

在项目目录使用 Python 3.11 运行以下命令。

```bash
python -m pip install -r requirements.txt
python -m scripts.run_pipeline index --mode snapshot
python -m scripts.run_pipeline web --mode snapshot
```

浏览器打开 <http://127.0.0.1:5085/>。在 Windows 上，安装依赖后也可以直接双击 `open_search.cmd`。

## 使用 HBase

启动 HBase 和 Thrift 后，检查 `config/settings.yaml` 中的连接地址和表名，再运行以下命令。

```bash
python -m scripts.run_pipeline import
python -m scripts.run_pipeline index
python -m scripts.run_pipeline web
```
