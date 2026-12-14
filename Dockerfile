FROM python:3.12-slim
WORKDIR /app
COPY . .
ENV PORT=8007
EXPOSE 8007
CMD ["python3", "app.py"]
