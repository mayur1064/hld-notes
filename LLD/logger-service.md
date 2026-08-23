![alt text](image.png)

![alt text](image-1.png)

# Implementation 

![alt text](image-2.png) ![alt text](image-3.png)

![alt text](image-4.png) ![alt text](image-5.png)

 ![alt text](image-6.png) ![alt text](image-7.png)

# Extensibility - 

## 1. How would you make `log()` non-blocking?

- Bounded blocking queue for Each Destination
- `log()` enqueues the record and returns immediately. Dedicated worker thread per destination drains the queue and does the actual write.
- What if the queue fills up? - Trade off Blocking vs Data loss
  - a. Block the Producer - `log()` - Not Sync again
  - b. Drop new messages with `stderr`

![alt text](image-8.png)

## 2. How would you support hierarchical named loggers?

- `LoggerFactory` which returns the logger instance for each class
- Each Logger will have reference to parent logger
- If the log threshold is not provided, derive it from parent package (Root at last)
